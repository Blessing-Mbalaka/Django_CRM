from urllib.parse import urlsplit
from django.core.management.base import BaseCommand,CommandError
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from apps.accounts.models import User
from apps.accounts.verification import request_verification,verification_origin
from apps.companies.models import EmailNotification
from apps.companies.tenancy import company_context


class Command(BaseCommand):
    help='Send a verification link for one existing account. Optional email correction is an operator recovery action, never an access bypass.'

    def add_arguments(self,parser):
        parser.add_argument('--company',required=True)
        parser.add_argument('--username',required=True)
        parser.add_argument('--email')
        parser.add_argument('--origin')
        parser.add_argument('--force',action='store_true')

    def handle(self,*args,**options):
        user=User.all_companies.select_related('company').filter(company__slug=options['company'],username=options['username'],is_active=True,company__is_active=True).first()
        if not user:
            raise CommandError('Choose an active account in an active company.')
        origin=options['origin'] or verification_origin()
        parts=urlsplit(origin)
        if parts.scheme not in ('http','https') or not parts.netloc or parts.username or parts.password or parts.query or parts.fragment or parts.path not in ('','/'):
            raise CommandError('Supply a public HTTP(S) origin without a path or credentials.')
        if options['email']:
            try:validate_email(options['email'])
            except ValidationError as exc:raise CommandError('Enter a valid email address.') from exc
            with company_context(user.company_id):
                user.email=options['email'];user.save(update_fields=['email'])
        if user.email_is_verified:
            self.stdout.write('This account is already verified; no email sent.')
            return
        challenge=request_verification(user,origin=origin,force=options['force'])
        if not challenge:
            raise CommandError('No email queued. Check the address and resend cooldown.')
        notification=EmailNotification.all_companies.get(company_id=user.company_id,event_key=f'verify:{user.pk}:{challenge.pk}')
        self.stdout.write(f'Verification email state: {notification.status}. No verification token was printed.')
