from dataclasses import dataclass
from enum import Enum

import requests
from django.conf import settings
from apps.companies.integrations import integration_value


class ProviderState(str, Enum):
    AVAILABLE = "available"
    NOT_CONFIGURED = "not_configured"
    UNAVAILABLE = "unavailable"
    TEMPORARILY_FAILING = "temporarily_failing"


@dataclass(frozen=True, slots=True)
class ProviderStatus:
    provider: str
    state: ProviderState
    message: str
    missing: tuple[str, ...] = ()


PROVIDER_REQUIREMENTS = {
    "smtp_email": ("EMAIL_HOST", "DEFAULT_FROM_EMAIL"),
    "twilio_sms": ("TWILIO_ACCOUNT_SID", "TWILIO_API_KEY", "TWILIO_API_SECRET", "TWILIO_AUTH_TOKEN", "TWILIO_STATUS_CALLBACK_URL"),
    "meta_whatsapp": ("META_GRAPH_API_VERSION", "META_ACCESS_TOKEN", "META_APP_SECRET", "META_WEBHOOK_VERIFY_TOKEN", "META_WHATSAPP_PHONE_NUMBER_ID", "META_WHATSAPP_BUSINESS_ACCOUNT_ID"),
    "meta_facebook": ("META_GRAPH_API_VERSION", "META_APP_SECRET", "META_FACEBOOK_PAGE_ID", "META_FACEBOOK_PAGE_ACCESS_TOKEN"),
    "meta_instagram": ("META_GRAPH_API_VERSION", "META_APP_SECRET", "META_INSTAGRAM_USER_ID", "META_INSTAGRAM_ACCESS_TOKEN", "MARKETING_PUBLIC_BASE_URL"),
}


def _missing_for(provider):
    missing = [name for name in PROVIDER_REQUIREMENTS[provider] if not (getattr(settings,name,"") if provider == "smtp_email" else integration_value(name,provider))]
    if provider == "smtp_email" and settings.EMAIL_BACKEND != "django.core.mail.backends.smtp.EmailBackend":
        missing.append("EMAIL_BACKEND")
    if provider == "twilio_sms" and not (
        integration_value("TWILIO_SMS_FROM_NUMBER",provider) or integration_value("TWILIO_MESSAGING_SERVICE_SID",provider)
    ):
        missing.append("TWILIO_SMS_FROM_NUMBER|TWILIO_MESSAGING_SERVICE_SID")
    return tuple(missing)


def _probe(provider):
    version = settings.META_GRAPH_API_VERSION
    if provider == "meta_whatsapp":
        resource_id, token = integration_value("META_WHATSAPP_PHONE_NUMBER_ID",provider), integration_value("META_ACCESS_TOKEN",provider)
    elif provider == "meta_facebook":
        resource_id, token = integration_value("META_FACEBOOK_PAGE_ID",provider), integration_value("META_FACEBOOK_PAGE_ACCESS_TOKEN",provider)
    elif provider == "meta_instagram":
        resource_id, token = integration_value("META_INSTAGRAM_USER_ID",provider), integration_value("META_INSTAGRAM_ACCESS_TOKEN",provider)
    else:
        return
    response = requests.get(
        f"https://graph.facebook.com/{version}/{resource_id}",
        headers={"Authorization": f"Bearer {token}"},
        timeout=(5, 15),
    )
    response.raise_for_status()


def provider_status(*, probe=False):
    statuses = {}
    for provider in PROVIDER_REQUIREMENTS:
        missing = _missing_for(provider)
        if missing:
            statuses[provider] = ProviderStatus(
                provider, ProviderState.NOT_CONFIGURED,
                "Not configured yet. Add the listed environment variables to enable this service.", missing,
            )
            continue
        if probe:
            try:
                _probe(provider)
            except Exception:
                statuses[provider] = ProviderStatus(
                    provider, ProviderState.TEMPORARILY_FAILING,
                    "Configured, but the provider is temporarily unavailable.",
                )
                continue
        statuses[provider] = ProviderStatus(provider, ProviderState.AVAILABLE, "Configured. Delivery has not been tested.")
    return statuses
