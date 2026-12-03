"""Company credentials stay encrypted server-side; views expose status only."""
import json
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from .models import Company, CompanyIntegration
from .tenancy import current_company_id

PROVIDERS = {
    'sme_finder': ('Find SMEs maps and company lookup', ('AFRIGIS_API_KEY','AFRIGIS_CLIENT_ID','AFRIGIS_CLIENT_SECRET','AFRIGIS_ACCESS_TOKEN','ORS_API_KEY','APP_USER_AGENT')),
    'twilio_sms': ('SMS', ('TWILIO_ACCOUNT_SID','TWILIO_API_KEY','TWILIO_API_SECRET','TWILIO_AUTH_TOKEN','TWILIO_SMS_FROM_NUMBER','TWILIO_MESSAGING_SERVICE_SID')),
    'meta_whatsapp': ('WhatsApp', ('META_ACCESS_TOKEN','META_APP_SECRET','META_WEBHOOK_VERIFY_TOKEN','META_WHATSAPP_PHONE_NUMBER_ID','META_WHATSAPP_BUSINESS_ACCOUNT_ID')),
    'meta_facebook': ('Facebook', ('META_APP_SECRET','META_FACEBOOK_PAGE_ID','META_FACEBOOK_PAGE_ACCESS_TOKEN')),
    'meta_instagram': ('Instagram', ('META_APP_SECRET','META_INSTAGRAM_USER_ID','META_INSTAGRAM_ACCESS_TOKEN')),
}
PUBLIC_DEFAULTS = {'META_GRAPH_API_VERSION','MARKETING_PUBLIC_BASE_URL','TWILIO_STATUS_CALLBACK_URL'}


def require_platform_admin(user):
    if not user.is_authenticated or not (user.is_superuser or (user.company.is_original and user.role in ('admin','dean'))):
        raise PermissionDenied('Platform administrator access is required.')


def cipher():
    try:
        return Fernet(settings.COMPANY_INTEGRATION_ENCRYPTION_KEY.encode('ascii'))
    except (ValueError, TypeError, UnicodeError) as exc:
        raise ImproperlyConfigured('Configure COMPANY_INTEGRATION_ENCRYPTION_KEY before saving company credentials.') from exc


def encrypt_values(company_id, provider, values):
    # Binding ciphertext to its owner prevents copying another company's record.
    return cipher().encrypt(json.dumps({'company':company_id,'provider':provider,'values':values}).encode()).decode()


def decrypt_values(record):
    if not record.encrypted_settings:
        return {}
    try:
        data = json.loads(cipher().decrypt(record.encrypted_settings.encode()))
        if data['company'] != record.company_id or data['provider'] != record.provider:
            raise ValueError('Credential owner mismatch')
        return data['values']
    except (InvalidToken, ValueError, KeyError, TypeError) as exc:
        raise ImproperlyConfigured('Stored company credentials cannot be read. Check the encryption key and restore the correct configuration.') from exc


def integration_value(name, provider):
    if provider not in PROVIDERS or (name not in PUBLIC_DEFAULTS and name not in PROVIDERS[provider][1]):
        return ''
    if name in PUBLIC_DEFAULTS:
        return getattr(settings, name, '')
    company_id = current_company_id()
    if not company_id:
        # Legacy original-company jobs/tests run without a request context.
        return getattr(settings, name, '')
    company = Company.objects.filter(pk=company_id, is_active=True).first()
    if not company:
        return ''
    record = CompanyIntegration.all_companies.filter(company_id=company_id,provider=provider).first()
    if record:
        if not record.is_enabled:
            return ''
        try:
            return decrypt_values(record).get(name, '')
        except ImproperlyConfigured:
            return ''  # Fail closed; never fall back to a different company's key.
    # System SMTP is shared explicitly. Paid/social identities are not shared
    # implicitly with every newly registered business.
    return getattr(settings, name, '') if company.is_original else ''


def integration_summary(company):
    result = []
    records = {r.provider:r for r in CompanyIntegration.all_companies.filter(company=company)}
    for provider, (label, fields) in PROVIDERS.items():
        record = records.get(provider)
        try:
            values = decrypt_values(record) if record else {}
            state = 'Disabled' if record and not record.is_enabled else ('Saved' if values else 'Not configured')
            if not record and company.is_original and any(getattr(settings,key,'') for key in fields):
                state = 'Environment values present'
        except ImproperlyConfigured:
            state = 'Encryption configuration required'
            values = {}
        result.append({'provider':provider,'label':label,'state':state,'saved_fields':[key for key in fields if values.get(key)],'updated_at':record.updated_at if record else None})
    return result
