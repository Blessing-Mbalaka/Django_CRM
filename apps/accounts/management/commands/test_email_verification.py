from uuid import uuid4
from urllib.parse import urlsplit
from django.conf import settings
from django.core.management.base import BaseCommand,CommandError
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from apps.accounts.models import User
from apps.accounts.verification import request_verification,verification_origin
from apps.companies.models import Company,EmailNotification
from apps.companies.tenancy import company_context


class Command(BaseCommand):
    help='Send one labelled verification email for an isolated, passwordless test account. No existing account is changed.'

    def add_arguments(self,parser):
        parser.add_argument('--to',required=True)
        parser.add_argument('--origin')

    def handle(self,*args,**options):
        if settings.EMAIL_BACKEND!='django.core.mail.backends.smtp.EmailBackend' or not settings.EMAIL_HOST or not settings.TRANSACTIONAL_EMAILS_ENABLED:
            raise CommandError('Configure SMTP and enable transactional emails first.')
        try:validate_email(options['to'])
        except ValidationError as exc:raise CommandError('Enter a valid test recipient.') from exc
        origin=options['origin'] or verification_origin()
        parts=urlsplit(origin)
        if parts.scheme not in ('http','https') or not parts.netloc or parts.username or parts.password or parts.query or parts.fragment or parts.path not in ('','/'):
            raise CommandError('Supply an HTTP(S) origin without a path or credentials.')
        company=Company.objects.create(name='Email verification test',slug='email-verify-test-'+uuid4().hex[:12])
        with company_context(company):
            user=User.objects.create_user(username='verification-test',email=options['to'],password=None,first_name='Verification',last_name='Test')
        challenge=request_verification(user,origin=origin,test=True)
        notification=EmailNotification.all_companies.get(company=company,event_key=f'verify:{user.pk}:{challenge.pk}') if challenge else None
        if not notification or notification.status!='sent':
            raise CommandError('The verification test was not accepted. Inspect the pending/failed email; do not resend blindly.')
        self.stdout.write(self.style.SUCCESS('SMTP accepted one labelled verification test. The link verifies only an isolated passwordless test account; existing users are unchanged.'))
