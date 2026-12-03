from io import StringIO
from unittest.mock import patch

from django.core.management import call_command, CommandError
from django.test import TestCase, override_settings

from apps.accounts.models import User
from apps.accounts.test_helpers import verified_user
from apps.academy.models import MentorInvitation, MentorProfile
from apps.companies.models import Company, EmailNotification


@override_settings(TRANSACTIONAL_EMAILS_ENABLED=True, EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend', EMAIL_HOST='smtp.example.test', EMAIL_DELIVERY_ASYNC=True)
class MentorSmtpCommandTests(TestCase):
    command_module = 'apps.academy.management.commands.test_mentor_onboarding_email'

    def setUp(self):
        self.company = Company.objects.get(pk=1)
        self.admin = verified_user(User.objects, company=self.company, username='mentor-smtp-admin', role='admin')
        self.options = dict(to='mentor-smtp@example.test', origin='https://companion.example.test', inviter=self.admin.username)

    def test_connection_failure_creates_no_invitation_or_mail(self):
        with patch(self.command_module + '.call_command', side_effect=CommandError('Connection unavailable')):
            with self.assertRaises(CommandError):
                call_command('test_mentor_onboarding_email', **self.options, stdout=StringIO())
        self.assertFalse(MentorInvitation.objects.exists())
        self.assertFalse(EmailNotification.all_companies.exists())

    def test_only_target_invitation_is_sent_and_rerun_does_not_duplicate(self):
        unrelated = EmailNotification.all_companies.create(company=self.company, recipient='other@example.test', event_key='unrelated-mail', kind='mentor_invitation', subject='Unrelated', text_body='Not part of this test')
        with patch(self.command_module + '.call_command'), patch('apps.companies.notifications.send_company_email', return_value=(object(), 1)) as sender:
            call_command('test_mentor_onboarding_email', **self.options, stdout=StringIO())
            call_command('test_mentor_onboarding_email', **self.options, stdout=StringIO())
        sender.assert_called_once()
        self.assertEqual(sender.call_args.kwargs['recipient'], self.options['to'])
        self.assertIn(self.options['origin'], sender.call_args.kwargs['body'])
        self.assertEqual(MentorInvitation.objects.count(), 1)
        self.assertEqual(EmailNotification.all_companies.filter(status='sent').count(), 1)
        unrelated.refresh_from_db()
        self.assertEqual(unrelated.status, 'pending')
        self.assertEqual(unrelated.attempts, 0)
        self.assertFalse(MentorProfile.objects.exists())

    def test_normal_business_owner_cannot_be_selected_as_platform_inviter(self):
        company = Company.objects.create(name='SME email test', slug='sme-email-test')
        owner = verified_user(User.all_companies, company=company, username='sme-smtp-owner', role='admin')
        with patch(self.command_module + '.call_command') as smtp:
            with self.assertRaises(CommandError):
                call_command('test_mentor_onboarding_email', **{**self.options, 'inviter': owner.username}, stdout=StringIO())
        smtp.assert_not_called()
        self.assertFalse(MentorInvitation.objects.exists())
