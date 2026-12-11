"""Durable database queue with atomic claims, leases and bounded retry backoff."""
import base64
import uuid
from datetime import timedelta
from django.db.models import Q, F
from django.utils import timezone
from django.core.files.uploadedfile import SimpleUploadedFile
from apps.ai.models import AIJob, AIConfiguration, KnowledgeSource, KnowledgeChunk
from apps.companies.tenancy import company_context
from .company_data import require_company


def enqueue(user, kind, payload):
    require_company(user, user.company_id)
    if kind == 'run':
        import hashlib
        import json
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        job, created = AIJob.objects.get_or_create(company_id=user.company_id, requested_by=user, request_key=payload['request_key'],
            defaults={'kind': kind, 'payload': payload, 'input_digest': digest})
        if not created and job.input_digest != digest:
            raise ValueError('This request key has already been used with different inputs.')
        return job
    return AIJob.objects.create(company_id=user.company_id, requested_by=user, kind=kind, payload=payload, status='staging' if kind == 'ingest' and 'data' not in payload else 'queued')


def process_one():
    now = timezone.now()
    AIJob.all_companies.filter(status='running', lease_until__lt=now, attempts__gte=3).update(status='failed', error='Worker stopped repeatedly. Retry the task after checking the worker service.', updated_at=now)
    eligible = Q(status__in=['queued', 'retrying'], available_at__lte=now) | Q(status='running', lease_until__lt=now)
    candidate = AIJob.all_companies.filter(eligible).order_by('created_at', 'id').first()
    if not candidate:
        return False
    token = uuid.uuid4()
    claimed = AIJob.all_companies.filter(pk=candidate.pk).filter(eligible).update(status='running', lease_token=token,
        lease_until=now + timedelta(minutes=15), attempts=F('attempts') + 1, updated_at=now)
    if not claimed:
        return True
    job = AIJob.all_companies.select_related('requested_by__company').get(pk=candidate.pk)
    try:
        with company_context(job.company_id):
            user = job.requested_by
            require_company(user, job.company_id)
            from apps.accounts.access_policy import can_manage_tool
            from apps.accounts.access_policy import can_access_app
            if not (can_access_app(user, 'bot') if job.kind == 'page_bot' else can_manage_tool(user, 'ai')):
                raise ValueError('Your AI access has been revoked. Ask your company owner for access.')
            if job.kind == 'readiness':
                if not user.is_superuser:
                    raise ValueError('Platform administrator access is required.')
                from .readiness import probe_model
                result = probe_model(job.payload['model'])
            elif job.kind == 'ingest':
                from .knowledge import iter_extract, ingest_source
                source = KnowledgeSource.objects.filter(company_id=job.company_id, pk=job.result.get('source_id')).first()
                if not source:
                    if job.upload:
                        with job.upload.open('rb') as upload:
                            source = ingest_source(user, job.payload['metadata'], iter_extract(upload))
                    else:
                        upload = SimpleUploadedFile(job.payload['name'], base64.b64decode(job.payload['data']))
                        source = ingest_source(user, job.payload['metadata'], iter_extract(upload))
                    AIJob.all_companies.filter(pk=job.pk, lease_token=token).update(result={'source_id': source.pk})
                if not source.original_file:
                    if job.upload:
                        # Transfer ownership of the private file; avoid copying a large textbook.
                        source.original_file.name = job.upload.name
                    else:
                        original = SimpleUploadedFile(job.payload['name'], base64.b64decode(job.payload['data']))
                        source.original_file.save(job.payload['name'], original, save=False)
                    source.original_filename = job.payload.get('name', 'document')[:255]
                    source.save(update_fields=['original_file', 'original_filename'])
                embedding_warning = ''
                config = AIConfiguration.objects.filter(company_id=job.company_id).first()
                if config and config.embedding_model:
                    from .embeddings import embed
                    from itertools import islice
                    chunks = iter(source.chunks.filter(company_id=job.company_id).order_by('position').iterator(chunk_size=16))
                    while True:
                        if not AIJob.all_companies.filter(pk=job.pk, lease_token=token, status='running').update(lease_until=timezone.now() + timedelta(minutes=15)):
                            raise ValueError('This task lease changed. The current worker will finish it.')
                        batch = list(islice(chunks, 16))
                        if not batch:
                            break
                        if all(item.embedding_model == config.embedding_model and item.embedding for item in batch):
                            continue
                        try:
                            vectors = embed(config.embedding_model, [item.text for item in batch])
                        except ValueError as exc:
                            if not config.embedding_model.startswith('sentence-transformers/'):
                                raise
                            embedding_warning = str(exc)
                            break
                        for chunk, vector in zip(batch, vectors):
                            KnowledgeChunk.objects.filter(company_id=job.company_id, pk=chunk.pk).update(embedding=vector, embedding_model=config.embedding_model)
                result = {'source_id': source.pk, 'message': 'Source indexed and ready for review.', 'embedding_warning': embedding_warning}
            elif job.kind == 'refine':
                if not (user.is_superuser or user.role in ('admin', 'dean')):
                    raise ValueError('Company administrator access is required to refine company details.')
                from .business_refinement import refine
                result = refine(user, job.payload['description'])
            elif job.kind == 'page_bot':
                from .page_bots import execute
                result = execute(user, job.payload)
            elif job.kind == 'run':
                from .studio import execute
                from apps.ai.models import Agent, AgentWorkflow
                payload = dict(job.payload)
                agent = Agent.objects.get(company_id=job.company_id, pk=payload.pop('agent_id')) if payload.get('agent_id') else None
                workflow = AgentWorkflow.objects.get(company_id=job.company_id, pk=payload.pop('workflow_id')) if payload.get('workflow_id') else None
                payload.pop('agent_id', None)
                payload.pop('workflow_id', None)
                run = execute(user, agent=agent, workflow=workflow, _retry=True, **payload)
                if run.status != 'completed':
                    raise ValueError(run.error or 'Agent execution failed.')
                result = {'run_id': run.pk, 'message': 'Advisor report completed.'}
            else:
                raise ValueError('Unknown background job type.')
        finished = AIJob.all_companies.filter(pk=job.pk, lease_token=token).update(status='completed', result=result, payload={}, error='', lease_until=None, updated_at=timezone.now())
        if finished and job.upload:
            retained = job.kind == 'ingest' and source.original_file.name == job.upload.name
            try:
                if not retained:
                    job.upload.delete(save=False)
            except OSError:
                pass  # Cleanup failure must not requeue a successfully indexed book.
            else:
                AIJob.all_companies.filter(pk=job.pk, lease_token=token, status='completed').update(upload='')
    except Exception as exc:
        error = str(exc)[:300] if isinstance(exc, ValueError) else 'The background task failed. Check configuration and retry.'
        AIJob.all_companies.filter(pk=job.pk, lease_token=token).update(status='failed' if job.attempts >= 3 else 'retrying',
            error=error, available_at=timezone.now() + timedelta(seconds=15 * 2 ** job.attempts), lease_until=None, updated_at=timezone.now())
    return True
