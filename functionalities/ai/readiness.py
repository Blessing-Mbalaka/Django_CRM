"""A synthetic queue round trip verifies the worker and actual model inference."""
from datetime import timedelta
from django.utils import timezone
from apps.ai.models import AIJob
from .page_bots import configuration


def model_for(user):
    return configuration(user, 'general').model


def probe_model(model):
    from .ollama import call
    result = call('/api/chat', {'model': model, 'stream': False,
        'messages': [{'role': 'user', 'content': 'Reply briefly to say you are ready to help with a business question.'}],
        'options': {'temperature': 0, 'num_predict': 32}})
    content = result.get('message', {}).get('content', '')
    if not isinstance(content, str) or not content.strip():
        raise ValueError('The model returned no conversational answer.')
    return {'ready': True, 'model': model}


def status(user):
    model = model_for(user)
    job = AIJob.all_companies.filter(company_id=user.company_id, kind='readiness').order_by('-created_at', '-pk').first()
    result = {'ready': False, 'state': 'unchecked', 'model': model,
        'message': 'AI has not been checked. Run the check to verify the default bot model and background worker.'}
    if not job or job.payload.get('model', job.result.get('model')) != model:
        return result
    result['checked_at'] = job.updated_at.isoformat()
    age = timezone.now() - job.created_at
    if job.status == 'completed' and job.result.get('ready'):
        if timezone.now() - job.updated_at < timedelta(minutes=5):
            result.update(ready=True, state='ready', message='Default bot model responded through the background worker. Checked within the last five minutes.')
        else:
            result.update(state='stale', message='The last successful check has expired. Check AI again.')
    elif job.status in ('retrying', 'failed'):
        result.update(state='unavailable', message=job.error or 'The AI check failed. Check the model and worker.')
    elif age > timedelta(minutes=3):
        result.update(state='unavailable', message='The check did not finish. Check the background worker, queue and model service.')
    else:
        result.update(state='checking', message='Waiting for the background worker and a real response from the default bot model.')
    return result
