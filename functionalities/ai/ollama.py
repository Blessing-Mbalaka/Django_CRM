"""Ollama transport uses a deployment-controlled local endpoint, never user URLs."""
import json
import requests
from django.conf import settings


def friendly_error(status, body):
    """Classify provider evidence without exposing raw errors or diagnosing guessed OOM."""
    text = str(body).lower()
    memory = ('out of memory', 'requires more system memory', 'not enough memory', 'insufficient memory',
        'unable to allocate', 'failed to allocate', 'cannot allocate memory', 'not enough system resources')
    if any(phrase in text for phrase in memory):
        return 'AI is not ready: there is not enough available system memory or GPU memory to load this model. Please try again later, close other applications, or select a smaller model.'
    if status in (429, 503):
        return 'AI is busy or still preparing the model. Please try again later.'
    if status == 404 and ('model' in text or 'not found' in text):
        return 'The selected AI model is not available in Ollama. Choose an installed model in AI Configuration, then try again.'
    if any(phrase in text for phrase in ('context length', 'input too long', 'prompt too long')):
        return 'This AI request is too large for the selected model. Shorten the question or select fewer knowledge sources, then try again.'
    if 'runner' in text or 'signal: killed' in text:
        return 'AI is not ready: the model stopped while loading or generating a response. Please try again later or select a smaller model.'
    return 'AI is temporarily unavailable and could not complete this request. Please try again later. If this continues, check AI Configuration and Ollama.'


def call(path, payload):
    session = requests.Session()
    session.trust_env = False
    try:
        response = session.post(getattr(settings, 'AI_OLLAMA_URL', 'http://127.0.0.1:11434').rstrip('/') + path,
            json=payload, timeout=(5, 120), allow_redirects=False)
        if response.status_code != 200:
            try:
                error = response.json().get('error', '')
            except (ValueError, AttributeError):
                error = ''
            raise ValueError(friendly_error(response.status_code, error))
        result = response.json()
        if not isinstance(result, dict):
            raise ValueError('AI returned an unreadable response. Please try again later.')
        if result.get('error'):
            raise ValueError(friendly_error(500, result['error']))
        return result
    except requests.Timeout:
        raise ValueError('AI is taking longer than expected. The model may still be starting or busy. Please try again later.')
    except requests.ConnectionError:
        raise ValueError('AI is not ready: the Ollama service cannot be reached. Start or restart Ollama, then try again.')
    except (requests.RequestException, json.JSONDecodeError):
        raise ValueError('AI could not return a usable response. Please try again later.')
    finally:
        session.close()


def complete(config, context, system_prompt=None):
    from .providers import SYSTEM_PROMPT, validate_completion
    body = call('/api/chat', {'model': config.model or 'tinyllama:latest', 'stream': False, 'format': 'json',
        'messages': [{'role': 'system', 'content': system_prompt or SYSTEM_PROMPT}, {'role': 'user', 'content': json.dumps(context)}],
        'options': {'temperature': .2, 'num_predict': 2500, 'num_ctx': 16384}})
    try:
        result = validate_completion(json.loads(body['message']['content']), set(context['allowed_ids']))
    except (KeyError, TypeError, json.JSONDecodeError):
        raise ValueError('Ollama returned an invalid structured answer. Retry or select another installed model.')
    result['provider'] = 'ollama'
    return result


def embed(model, texts):
    vectors = call('/api/embed', {'model': model, 'input': texts})['embeddings']
    import math
    if len(vectors) != len(texts) or any(not row or len(row) > 8192 or any(not isinstance(x, (int, float)) or not math.isfinite(x) for x in row) for row in vectors):
        raise ValueError('Ollama returned invalid embeddings.')
    return vectors
