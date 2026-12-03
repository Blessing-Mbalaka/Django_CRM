"""Send one requested, real mentor invitation without draining the email outbox."""
from urllib.parse import urlsplit
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.test.utils import override_settings
from django.utils import timezone

from apps.accounts.models import User
from apps.academy.matching_forms import InviteMentorForm
from apps.academy.models import MentorInvitation
from apps.academy.mentor_invitations import invite_mentor, resend_mentor_invitation
from apps.academy.permissions import is_academy_manager
from apps.companies.models import EmailNotification
from apps.companies.notifications import deliver_notification
from apps.companies.tenancy import company_context


class Command(BaseCommand):
    help = 'Check SMTP and send/retry only the requested recipient\'s real mentor invitation. Acceptance and registration remain manual.'

    def add_arguments(self, parser):
        parser.add_argument('--to', required=True)
        parser.add_argument('--origin', required=True, help='Running application origin reachable from the recipient device.')
        parser.add_argument('--name', default='Mentor onboarding test')
        parser.add_argument('--inviter', help='Optional existing original-company platform administrator username.')

    def handle(self, *args, **options):
        origin = options['origin'].rstrip('/')
        try:
            parts = urlsplit(origin)
            valid = parts.scheme in ('https', 'http') and bool(parts.hostname) and not parts.username and not parts.password and not parts.path and not parts.query and not parts.fragment
            parts.port  # Validate the optional port without making a connection.
        except ValueError:
            valid = False
        if not valid or (not settings.DEBUG and parts.scheme != 'https'):
            raise CommandError('Use the running app origin, e.g. http://192.168.7.108:8000 locally or the public HTTPS domain in production.')
        if not settings.TRANSACTIONAL_EMAILS_ENABLED:
            raise CommandError('Enable TRANSACTIONAL_EMAILS_ENABLED before testing onboarding.')
        form = InviteMentorForm({'name': options['name'], 'email': options['to']})
        if not form.is_valid():
            raise CommandError(' '.join(str(message) for errors in form.errors.values() for message in errors))
        candidates = User.all_companies.select_related('company').filter(company__is_original=True, company__is_active=True, is_active=True).order_by('pk')
        if options.get('inviter'):
            candidates = candidates.filter(username=options['inviter'])
        inviter = next((user for user in candidates if user.has_verified_access and is_academy_manager(user)), None)
        if not inviter:
            raise CommandError('A verified, active original-company platform administrator is required. Inventory demo users cannot invite mentors.')
        # No invitation/outbox writes occur if connectivity/authentication fails.
        call_command('check_smtp_connection', stdout=self.stdout)
        recipient = form.cleaned_data['email']
        with company_context(inviter.company), override_settings(EMAIL_DELIVERY_ASYNC=True):
            invitation = MentorInvitation.objects.filter(email=recipient, status__in=['pending', 'accepted'], expires_at__gt=timezone.now()).order_by('-created_at').first()
            if invitation and invitation.status == 'accepted':
                self.stdout.write('This invitation has already been accepted. Finish mentor registration; no email was sent.')
                return
            if not invitation:
                invitation = invite_mentor(form.cleaned_data, inviter, origin)
            prefix = f'mentor-invitation:{invitation.pk}'
            def latest_mail():
                return EmailNotification.all_companies.filter(Q(event_key=prefix) | Q(event_key__startswith=prefix + ':'), recipient=recipient, kind='mentor_invitation').order_by('-created_at', '-pk').first()
            mail = latest_mail()
            if mail and mail.status == 'sent':
                self.stdout.write('SMTP already accepted this invitation. Check the recipient inbox/spam folder. No duplicate was sent; use Administration → Resend for an intentional replacement.')
                return
            expected_link = origin + '/accounts/mentors/invitations/'
            if not mail or expected_link not in mail.text_body or mail.attempts >= 3 or mail.status == 'cancelled':
                try:
                    resend_mentor_invitation(invitation.pk, origin)
                except ValidationError as exc:
                    raise CommandError(' '.join(exc.messages)) from None
                mail = latest_mail()
            if not mail:
                raise CommandError('No invitation email was queued. Check transactional email settings.')
            if not deliver_notification(mail.pk):
                mail.refresh_from_db()
                raise CommandError(f'Invitation saved, but SMTP acceptance is not confirmed (email status: {mail.status}). No other outbox messages were processed.')
        self.stdout.write(self.style.SUCCESS(f'SMTP accepted one mentor invitation to {recipient}. Confirm actual inbox receipt separately.'))
        self.stdout.write('Open the invitation signed out or in a private browser, accept, register your own password, verify the follow-up email, then sign in via Mentor sign in. Platform approval remains separate.')
