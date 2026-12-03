"""Disk-backed extraction and batched indexing of entire textbook uploads."""
import codecs
import hashlib
import zipfile
from pathlib import Path
from itertools import islice
from xml.etree import ElementTree
from apps.ai.models import KnowledgeSource, KnowledgeChunk

MAX_UPLOAD = 300 * 1024 * 1024
MAX_TEXT = 100_000_000


def iter_extract(upload):
    if upload.size > MAX_UPLOAD:
        raise ValueError('Upload limit is 300 MB.')
    upload.seek(0)
    suffix = Path(upload.name).suffix.lower()
    total = 0
    if suffix in ('.txt', '.md'):
        decoder = codecs.getincrementaldecoder('utf-8-sig')()
        pending, part = '', 0
        while True:
            block = upload.read(256 * 1024)
            pending += decoder.decode(block, final=not block)
            if not block or len(pending) >= 256 * 1024:
                cut = len(pending) if not block else max(pending.rfind('\n'), pending.rfind(' '))
                if cut <= 0:
                    cut = len(pending)
                text, pending = pending[:cut], pending[cut:]
                total += len(text)
                if total > MAX_TEXT:
                    raise ValueError('Text exceeds 100 million characters; split the book into volumes.')
                part += 1
                yield f'text section {part}', text
            if not block:
                break
    elif suffix == '.pdf':
        from pypdf import PdfReader
        reader = PdfReader(upload)
        if reader.is_encrypted or len(reader.pages) > 20000:
            raise ValueError('Use an unencrypted PDF with at most 20,000 pages; split larger books into volumes.')
        for index, page in enumerate(reader.pages, 1):
            contents = page.get_contents()
            if contents and len(contents.get_data()) > 100 * 1024 * 1024:
                raise ValueError('A PDF page exceeds 100 MB of decompressed content.')
            text = page.extract_text() or ''
            total += len(text)
            if total > MAX_TEXT:
                raise ValueError('Text exceeds 100 million characters; split the book into volumes.')
            yield f'page {index}', text
    elif suffix == '.docx':
        with zipfile.ZipFile(upload) as archive:
            info = archive.getinfo('word/document.xml')
            if info.file_size > 512 * 1024 * 1024:
                raise ValueError('DOCX body XML exceeds 512 MB; split it into volumes.')
            with archive.open(info) as stream:
                prefix = stream.read(65536)
                if b'<!DOCTYPE' in prefix.upper() or b'<!ENTITY' in prefix.upper():
                    raise ValueError('XML entities are not supported.')
            with archive.open(info) as stream:
                index = 0
                for _, element in ElementTree.iterparse(stream, events=['end']):
                    if element.tag == '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p':
                        index += 1
                        text = ''.join(element.itertext())
                        total += len(text)
                        if total > MAX_TEXT:
                            raise ValueError('Text exceeds 100 million characters; split the book into volumes.')
                        yield f'paragraph {index}', text
                        element.clear()
    else:
        raise ValueError('Supported formats: PDF, DOCX, TXT and MD. Scanned PDFs require OCR first.')


def ingest_source(user, metadata, pages):
    from .knowledge import clean_pages
    source = KnowledgeSource.objects.create(company_id=user.company_id, uploaded_by=user, status='indexing', cleaned_text='', checksum='', **metadata)
    iterator, digest = iter(pages), hashlib.sha256()
    position, total, page_count, removed = 0, 0, 0, 0
    preview, carry = '', []
    try:
        while True:
            batch = list(islice(iterator, 32))
            if not batch:
                break
            page_count += len(batch)
            if not any(text.strip() for _, text in batch):
                continue
            try:
                cleaned, report = clean_pages(batch)
            except ValueError as exc:
                if 'No usable text' in str(exc):
                    continue
                raise
            removed += report['noise_lines_removed']
            objects = []
            for locator, text in cleaned:
                total += len(text)
                if total > MAX_TEXT:
                    raise ValueError('Text exceeds 100 million characters; split the book into volumes.')
                digest.update((locator + '\n' + text + '\n').encode())
                preview += (f'[{locator}]\n{text}\n\n')[:max(0, 100000-len(preview))]
                words = carry + text.split()
                for start in range(0, len(words), 220):
                    section = words[start:start+260]
                    if section:
                        objects.append(KnowledgeChunk(company_id=user.company_id, source=source,
                            locator=f'{locator}, section {position+1}, with preceding overlap'[:100], text=' '.join(section), position=position))
                        position += 1
                    if start+260 >= len(words):
                        break
                carry = words[-40:]
                if len(objects) >= 200:
                    KnowledgeChunk.objects.bulk_create(objects, batch_size=100)
                    objects = []
            if objects:
                KnowledgeChunk.objects.bulk_create(objects, batch_size=100)
        if not position:
            raise ValueError('No usable text found. Scanned PDFs require OCR first.')
        source.cleaned_text = preview
        source.checksum = digest.hexdigest()
        source.status = 'pending'
        source.cleaning_report = {'version': '2.0', 'pages': page_count, 'chunks': position, 'characters_after': total,
            'noise_lines_removed': removed, 'preview_truncated': total > 100000,
            'warning': 'Review preview is limited to 100,000 characters. All extracted text is indexed in chunks; sample later sections before approval.'}
        source.save(update_fields=['cleaned_text','checksum','status','cleaning_report'])
    except Exception:
        source.status = 'failed'
        source.review_notes = 'Ingestion did not complete. Partial chunks cannot be retrieved. Check the background task error.'
        source.save(update_fields=['status','review_notes'])
        raise
    return source
