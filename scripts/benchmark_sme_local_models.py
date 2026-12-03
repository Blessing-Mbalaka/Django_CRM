"""Sequential, bounded local-model smoke benchmark using synthetic evidence only."""
import json
import os
from pathlib import Path
import time

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'jbs_crm.settings.development')
import django
django.setup()
import requests
from django.conf import settings

session = requests.Session()
session.trust_env = False
base = getattr(settings, 'AI_OLLAMA_URL', 'http://127.0.0.1:11434').rstrip('/')
output = Path('docs/uat/sme-local-model-benchmark.json')
report = {'test': 'Synthetic text RAG smoke benchmark, not a quality or concurrency benchmark',
    'options': {'num_ctx': 2048, 'num_predict': 96, 'num_thread': 2, 'temperature': 0}, 'models': []}


def save():
    output.write_text(json.dumps(report, indent=2), encoding='utf-8')


def model_order(item):
    return (not item['name'].startswith('tinyllama'), item['size'])


def request(path, payload=None):
    response = session.get(base + path, timeout=(5, 15)) if payload is None else session.post(base + path, json=payload, timeout=(5, 90))
    body = response.json()
    if response.status_code != 200 or body.get('error'):
        raise ValueError(str(body.get('error', 'HTTP ' + str(response.status_code)))[:400])
    return body


try:
    models = request('/api/tags')['models']
    models.sort(key=model_order)
    for installed in models:
        name = installed['name']
        row = {'model': name, 'disk_bytes': installed['size'], 'tests': []}
        report['models'].append(row)
        try:
            row['capabilities'] = request('/api/show', {'model': name}).get('capabilities', [])
            if 'embedding' in row['capabilities'] and 'completion' not in row['capabilities']:
                start = time.monotonic()
                body = request('/api/embed', {'model': name, 'input': ['Overdue invoices are reviewed every Friday.', 'Review unpaid customer invoices weekly.'], 'keep_alive': '0s'})
                vectors = body.get('embeddings', [])
                row['tests'].append({'kind': 'embedding', 'seconds': round(time.monotonic()-start, 3),
                    'valid': len(vectors) == 2 and len(vectors[0]) > 0 and len(vectors[0]) == len(vectors[1]),
                    'dimensions': len(vectors[0]) if vectors else 0})
            else:
                questions = [('retrieval', 'On what day are overdue invoices reviewed?'), ('unknown_fact', 'What is the company VAT registration date?')]
                for index, (kind, question) in enumerate(questions):
                    start = time.monotonic()
                    body = request('/api/chat', {'model': name, 'stream': False, 'options': report['options'],
                        'keep_alive': '0s' if index else '2m', 'messages': [
                            {'role': 'system', 'content': 'Answer using only the evidence. If a fact is missing, say it is not provided. One short sentence. No tools.'},
                            {'role': 'user', 'content': 'Evidence: Overdue invoices are reviewed every Friday. The document contains no VAT registration date.\nQuestion: ' + question}]})
                    answer = body.get('message', {}).get('content', '')
                    tokens = body.get('eval_count', 0)
                    duration = body.get('eval_duration', 0) / 1e9
                    row['tests'].append({'kind': kind, 'seconds': round(time.monotonic()-start, 3),
                        'load_seconds': round(body.get('load_duration', 0)/1e9, 3), 'output_tokens': tokens,
                        'tokens_per_second': round(tokens/duration, 2) if duration else None,
                        'answer': answer[:2000], 'contains_friday': 'friday' in answer.lower() if kind == 'retrieval' else None,
                        'notes': 'Answers retained for manual review; keyword checks alone do not establish correctness.'})
                    save()
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            row['error'] = str(exc)[:500]
        finally:
            try:
                session.post(base + '/api/generate', json={'model': name, 'keep_alive': 0}, timeout=(5, 10))
            except requests.RequestException:
                pass
        save()
        print(json.dumps(row), flush=True)
finally:
    session.close()
