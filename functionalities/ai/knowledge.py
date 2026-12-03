"""Bounded extraction, conservative noise removal and reviewed-source retrieval."""
import hashlib
import io
import re
import unicodedata
import zipfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

from django.db import transaction
from django.utils.html import strip_tags
from apps.ai.models import AgentSource, KnowledgeSource, KnowledgeChunk
from .intelligence.ranking import bm25

from .large_ingestion import MAX_UPLOAD, MAX_TEXT, iter_extract


def extract_upload(upload):
    return list(iter_extract(upload))


def clean_pages(pages):
    """Remove repeated page margins, standalone page numbers and obvious TOC rows."""
    margins = Counter()
    prepared = []
    for locator, raw in pages:
        raw = unicodedata.normalize('NFKC', raw).replace('\x00', '')
        raw = re.sub(r'(?<=\w)-\s*\n\s*(?=\w)', '', raw)
        lines = [re.sub(r'[\t ]+', ' ', line).strip() for line in raw.splitlines()]
        nonempty = [line for line in lines if line]
        if locator.startswith('page '):
            margins.update(set(nonempty[:2] + nonempty[-2:]))
        prepared.append((locator, lines))
    repeated = {line for line, count in margins.items() if len(pages) >= 3 and count >= max(3, len(pages) * .6) and len(line) < 140}
    cleaned, removed = [], 0
    for locator, lines in prepared:
        kept = []
        nonempty_indexes = [index for index, line in enumerate(lines) if line]
        edges = set(nonempty_indexes[:2] + nonempty_indexes[-2:])
        for index, line in enumerate(lines):
            noise = (line in repeated and index in edges) or re.fullmatch(r'(?:page\s+)?\d{1,5}(?:\s+(?:of|/)\s+\d+)?', line, re.I) or re.search(r'\.{4,}\s*\d+\s*$', line)
            if noise:
                removed += 1
                continue
            kept.append(line)
        text = re.sub(r'\n{3,}', '\n\n', '\n'.join(kept)).strip()
        if text:
            cleaned.append((locator, text))
    if not cleaned:
        raise ValueError('No usable text found. Scanned PDFs require OCR before upload.')
    report = {'version': '1.0', 'pages': len(pages), 'noise_lines_removed': removed, 'repeated_margins': sorted(repeated),
              'characters_after': sum(len(text) for _, text in cleaned), 'warning': 'Automatic cleanup is conservative. Review the cleaned preview for OCR errors, missing tables and removed content before verification.'}
    return cleaned, report


from .large_ingestion import ingest_source


def retrieve_sources(agent, question, limit=5, user=None):
    source_ids = AgentSource.objects.filter(company_id=agent.company_id, agent=agent).values_list('source_id', flat=True)
    queryset = KnowledgeChunk.objects.filter(company_id=agent.company_id, source_id__in=source_ids,
        source__company_id=agent.company_id, source__status='verified', source__rights_confirmed=True).select_related('source').defer('embedding', 'source__cleaned_text').order_by('id')
    from .data_access import source_queryset
    if user is None:
        queryset = queryset.filter(source__access_tool='company')
    else:
        queryset = queryset.filter(source_id__in=source_queryset(user, for_bot=True).values('pk'))
    from .search_policy import rank_all_chunks
    candidates = rank_all_chunks(question, queryset)
    scores = [item[0] for item in candidates]
    chunks = [item[1] for item in candidates]
    retrieval_method = 'BM25'
    from apps.ai.models import AIConfiguration
    config = AIConfiguration.objects.filter(company_id=agent.company_id).first()
    if config and config.embedding_model and any(chunk.embedding_model == config.embedding_model and chunk.embedding for chunk in chunks):
        try:
            from .embeddings import embed
            import math
            query_vector = embed(config.embedding_model, [question[:6000]])[0]
            retrieval_method = 'Hybrid BM25 and embedding cosine similarity'
            for index, chunk in enumerate(chunks):
                vector = chunk.embedding
                if chunk.embedding_model != config.embedding_model or len(vector) != len(query_vector):
                    continue
                norm = math.sqrt(sum(x*x for x in vector) * sum(x*x for x in query_vector))
                cosine = sum(x*y for x, y in zip(vector, query_vector)) / norm if norm else 0
                scores[index] = scores[index] / (1 + scores[index]) + max(cosine, 0)
        except (ValueError, KeyError):
            pass
    ranked = sorted(zip(scores, chunks), key=ranking_score, reverse=True)
    return [{'id': f'C{chunk.pk}', 'title': chunk.source.title, 'kind': chunk.source.kind, 'author': chunk.source.author,
        'url': chunk.source.source_url, 'license': chunk.source.license, 'locator': chunk.locator, 'text': chunk.text,
        'checksum': chunk.source.checksum, 'verified_at': chunk.source.reviewed_at.isoformat() if chunk.source.reviewed_at else None,
        'download_url': f'/api/v1/ai/studio/sources/{chunk.source_id}/download/' if chunk.source.original_file else '',
        'score': round(score, 5), 'method': retrieval_method + ' (relevance score, not confidence)'} for score, chunk in ranked[:limit] if score > 0]


def ranking_score(pair):
    return pair[0]
