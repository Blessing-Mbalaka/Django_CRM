import re

from django.conf import settings
from apps.companies.integrations import integration_value
from twilio.request_validator import RequestValidator
from twilio.rest import Client

from .base import ProviderError, ProviderResult


E164_PATTERN = re.compile(r"^\+[1-9]\d{7,14}$")


def _normalized_status(status):
    status = (status or "accepted").lower()
    if status in {"queued", "accepted", "scheduled"}:
        return "accepted"
    if status in {"sending", "sent"}:
        return "sent"
    if status in {"delivered", "read", "failed", "undelivered"}:
        return "failed" if status == "undelivered" else status
    return "accepted"


def send_sms(message):
    if not E164_PATTERN.fullmatch(message.destination or ""):
        raise ProviderError("SMS destination must use E.164 format.", retryable=False)
    required = (integration_value('TWILIO_ACCOUNT_SID', 'twilio_sms'), integration_value('TWILIO_API_KEY', 'twilio_sms'), integration_value('TWILIO_API_SECRET', 'twilio_sms'))
    if not all(required):
        raise ProviderError("Twilio SMS is not configured.", retryable=False)
    sender_number = integration_value('TWILIO_SMS_FROM_NUMBER', 'twilio_sms')
    messaging_service = integration_value('TWILIO_MESSAGING_SERVICE_SID', 'twilio_sms')
    if not sender_number and not messaging_service:
        raise ProviderError("Twilio SMS has no configured sender.", retryable=False)

    callback = integration_value('TWILIO_STATUS_CALLBACK_URL', 'twilio_sms')
    if getattr(message,'company_id',1) != 1:
        from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
        parts = urlsplit(callback)
        query = dict(parse_qsl(parts.query))
        query['company'] = message.company.slug
        callback = urlunsplit((parts.scheme,parts.netloc,parts.path,urlencode(query),parts.fragment))
    kwargs = {
        "to": message.destination,
        "body": message.content_snapshot,
        "status_callback": callback,
    }
    if messaging_service:
        kwargs["messaging_service_sid"] = messaging_service
    else:
        kwargs["from_"] = sender_number
    try:
        client = Client(integration_value('TWILIO_API_KEY', 'twilio_sms'), integration_value('TWILIO_API_SECRET', 'twilio_sms'), account_sid=integration_value('TWILIO_ACCOUNT_SID', 'twilio_sms'))
        response = client.messages.create(**kwargs)
    except Exception as exc:
        status_code = getattr(exc, "status", None)
        code = getattr(exc, "code", None)
        retryable = status_code == 429 or bool(status_code and status_code >= 500)
        raise ProviderError(
            "Twilio SMS rejected the request." if not retryable else "Twilio SMS is temporarily unavailable.",
            retryable=retryable,
            status_code=status_code,
            safe_details={"provider_code": code} if code is not None else {},
        ) from exc
    return ProviderResult(
        str(response.sid),
        _normalized_status(getattr(response, "status", "accepted")),
        {"provider_status": getattr(response, "status", "")},
        retryable=False,
    )


def validate_twilio_request(*, url, params, signature):
    if not integration_value('TWILIO_AUTH_TOKEN', 'twilio_sms') or not signature:
        return False
    return RequestValidator(integration_value('TWILIO_AUTH_TOKEN', 'twilio_sms')).validate(url, params, signature)
