from django.conf import settings
from apps.companies.emailing import send_company_email
from .base import ProviderError, ProviderResult


def send_email(message):
    if settings.EMAIL_BACKEND != 'django.core.mail.backends.smtp.EmailBackend' or not settings.EMAIL_HOST:
        raise ProviderError('System SMTP email is not configured.',retryable=False)
    try:
        email, count = send_company_email(company=message.company,recipient=message.destination,
            subject=message.subject_snapshot,body=message.content_snapshot,html_body=message.html_snapshot)
    except Exception as exc:
        # SMTP errors can contain server/user details. Persist only a safe error.
        raise ProviderError('System email could not be sent. Contact the platform administrator.',retryable=True) from exc
    if count != 1:
        raise ProviderError('The SMTP server did not accept the email.',retryable=True)
    # SMTP acceptance does not prove inbox delivery. No delivery webhook is implied.
    return ProviderResult(email.extra_headers['Message-ID'], 'accepted', {'transport':'django_smtp'},retryable=False)
