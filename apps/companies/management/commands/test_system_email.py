from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from apps.companies.models import Company
from apps.companies.emailing import send_company_email


class Command(BaseCommand):
    help = 'Send one explicitly requested company-branded SMTP test email.'

    def add_arguments(self, parser):
        parser.add_argument('--company',required=True)
        parser.add_argument('--to',required=True)

    def handle(self, *args, **options):
        if settings.EMAIL_BACKEND != 'django.core.mail.backends.smtp.EmailBackend' or not settings.EMAIL_HOST:
            raise CommandError('Configure EMAIL_BACKEND and EMAIL_HOST in .env first, then restart.')
        if settings.EMAIL_USE_TLS and settings.EMAIL_USE_SSL:
            raise CommandError('Enable EMAIL_USE_TLS or EMAIL_USE_SSL, not both.')
        company = Company.objects.filter(slug=options['company'],is_active=True).first()
        if not company:
            raise CommandError('Choose an active company code.')
        try:
            validate_email(options['to'])
        except ValidationError as exc:
            raise CommandError('Enter a valid recipient address.') from exc
        try:
            _, count = send_company_email(company=company,recipient=options['to'],subject='System email test',body='Your company-branded system SMTP email is working. This is an explicitly requested test message.')
        except Exception as exc:
            raise CommandError('SMTP test failed. Check the mail settings and server connection; no credentials were printed.') from exc
        if count != 1:
            raise CommandError('The mail server did not accept the message.')
        self.stdout.write(self.style.SUCCESS('SMTP server accepted one company-branded test email. Confirm inbox receipt separately.'))
