"""Authenticate to the configured mail server without sending a message."""
from django.conf import settings
from django.core.mail import get_connection
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Check SMTP connectivity and authentication. Does not send email.'

    def handle(self, *args, **options):
        if settings.EMAIL_BACKEND != 'django.core.mail.backends.smtp.EmailBackend' or not settings.EMAIL_HOST:
            raise CommandError('Configure the system SMTP backend and host first.')
        try:
            connection = get_connection(fail_silently=False, timeout=10)
            connection.open()
            connection.close()
        except Exception as exc:
            codes = ', '.join(f'{name}={getattr(exc, name)}' for name in ('errno', 'winerror', 'smtp_code') if isinstance(getattr(exc, name, None), int))
            detail = type(exc).__name__ + (f'; {codes}' if codes else '')
            raise CommandError(f'SMTP connection/authentication could not be verified ({detail}). No message was sent; no credentials were printed.') from None
        self.stdout.write(self.style.SUCCESS('SMTP connection and configured authentication succeeded. No email was sent; inbox delivery remains a separate test.'))
