from urllib.parse import urlsplit
from django.conf import settings
from django.core.checks import Error, Warning, register
from .integrations import cipher


@register()
def company_configuration_checks(app_configs, **kwargs):
    issues = []
    if settings.EMAIL_USE_TLS and settings.EMAIL_USE_SSL:
        issues.append(Error('Use EMAIL_USE_TLS or EMAIL_USE_SSL, not both.',id='companies.E001'))
    if settings.COMPANY_INTEGRATIONS_UI_ENABLED:
        try:
            cipher()
        except Exception:
            issues.append(Warning('Company API management requires a valid COMPANY_INTEGRATION_ENCRYPTION_KEY before credentials can be saved.',id='companies.W001'))
    if settings.PUBLIC_APP_URL:
        value = urlsplit(settings.PUBLIC_APP_URL)
        if value.scheme not in ('http','https') or not value.netloc or value.username or value.password or value.query or value.fragment or value.path not in ('','/'):
            issues.append(Error('PUBLIC_APP_URL must be an HTTP(S) origin without a path or credentials.',id='companies.E002'))
    return issues
