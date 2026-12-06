import re
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from apps.companies.models import Company, EmailNotification
from apps.companies.tenancy import company_context
from .invitations import issue_invitation
from .models import User, EmployeeInvitation
from .test_helpers import verified_user


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
                   PUBLIC_APP_URL='http://testserver', TESTING_NOTIFICATIONS=True,
                   TRANSACTIONAL_EMAILS_ENABLED=True)
class PasswordLinkTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(name='Password Links', slug='password-links')
        with company_context(self.company):
            self.user = verified_user(User.objects, username='owner', email='owner@example.test',
                                      password='Old-pass-1234!', role='admin')

    def reset_url(self, token=None):
        return reverse('accounts:password_reset_confirm', kwargs={
            'uidb64': urlsafe_base64_encode(force_bytes(self.user.pk)),
            'token': token or default_token_generator.make_token(self.user)})

    def test_emailed_link_works_across_company_and_browser_and_is_single_use(self):
        response = self.client.post(reverse('accounts:password_reset'), {'email': self.user.email})
        self.assertEqual(response.status_code, 302)
        url = re.search(r'http://testserver(/accounts/password-reset/[^\s]+)', mail.outbox[-1].body).group(1)
        browser = Client()
        opened = browser.get(url, follow=True)
        self.assertTrue(opened.context['validlink'])
        # Reloads of the safe URL must keep the valid reset token in the session.
        safe_url = opened.redirect_chain[-1][0]
        self.assertTrue(browser.get(safe_url).context['validlink'])
        response = browser.post(safe_url, {'new_password1': 'New-pass-9273!', 'new_password2': 'New-pass-9273!'})
        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('New-pass-9273!'))
        self.assertFalse(Client().get(url, follow=True).context['validlink'])

    def test_expired_and_tampered_reset_links_cannot_change_password(self):
        with patch.object(default_token_generator, '_now', return_value=timezone.now().replace(tzinfo=None)-timedelta(days=2)):
            url = self.reset_url()
        self.assertFalse(self.client.get(url, follow=True).context['validlink'])
        self.assertFalse(self.client.get(self.reset_url('tampered'), follow=True).context['validlink'])

    def test_reset_form_is_visible_when_already_signed_in(self):
        self.client.force_login(self.user)
        self.user.refresh_from_db()
        response = self.client.get(self.reset_url(), follow=True)
        self.assertTrue(response.context['validlink'])
        self.assertContains(response, 'name="new_password1"')

    def invite(self):
        with company_context(self.company):
            employee = User.objects.create_user(username='new-employee', email='employee@example.test',
                                                invitation_pending=True)
            with self.captureOnCommitCallbacks(execute=True):
                invitation = issue_invitation(employee, inviter=self.user, origin='http://testserver')
        token = re.search(r'/accounts/invitations/([^/]+)/', mail.outbox[-1].body).group(1)
        return employee, invitation, reverse('accounts:accept_invitation', kwargs={'token': token})

    def test_initial_password_link_survives_get_and_sets_password_only_once(self):
        employee, invitation, url = self.invite()
        for browser in (Client(), self.client):
            self.assertEqual(browser.get(url).context['state'], 'confirm')
        result = self.client.post(url, {'new_password1': 'Quartz-River-9273!', 'new_password2': 'Quartz-River-9273!'})
        self.assertEqual(result.context['state'], 'accepted')
        employee.refresh_from_db()
        self.assertTrue(employee.check_password('Quartz-River-9273!'))
        self.assertFalse(employee.invitation_pending)
        self.assertEqual(Client().get(url).context['state'], 'invalid')

    def test_expired_initial_password_link_does_not_accept(self):
        employee, invitation, url = self.invite()
        EmployeeInvitation.all_companies.filter(pk=invitation.pk).update(expires_at=timezone.now()-timedelta(seconds=1))
        self.assertEqual(self.client.get(url).context['state'], 'invalid')
        self.assertEqual(self.client.post(url, {'new_password1':'Employee-9273!', 'new_password2':'Employee-9273!'}).context['state'], 'invalid')

    @override_settings(EMAIL_DELIVERY_ASYNC=True)
    def test_async_reset_returns_without_smtp_then_worker_sends_company_branded_valid_link(self):
        with patch('apps.companies.notifications.send_company_email') as smtp:
            response = self.client.post(reverse('accounts:password_reset'), {'email':self.user.email})
            self.assertEqual(response.status_code, 302)
            smtp.assert_not_called()
        pending = EmailNotification.all_companies.get(kind='password_reset')
        self.assertEqual(pending.company_id, self.company.pk)
        self.assertIn(self.company.name, pending.subject)
        self.assertIn(self.company.name, pending.html_body)
        self.assertNotIn('Test Company', pending.html_body)
        call_command('run_email_worker', once=True)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(self.company.name, mail.outbox[0].from_email)
        self.assertEqual(mail.outbox[0].alternatives[0].content.count('<!doctype html>'), 1)
        url = re.search(r'http://testserver(/accounts/password-reset/[^\s]+)', mail.outbox[0].body).group(1)
        self.assertTrue(Client().get(url, follow=True).context['validlink'])
        pending.refresh_from_db()
        self.assertEqual(pending.status, 'sent')
        self.assertNotIn(url, pending.text_body)
        call_command('run_email_worker', once=True)
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(EMAIL_DELIVERY_ASYNC=True)
    def test_worker_retries_smtp_failure_and_does_not_send_expired_reset(self):
        self.client.post(reverse('accounts:password_reset'), {'email':self.user.email})
        pending = EmailNotification.all_companies.get(kind='password_reset')
        with patch('apps.companies.notifications.send_company_email', side_effect=RuntimeError('private SMTP detail')):
            call_command('run_email_worker', once=True)
        pending.refresh_from_db()
        self.assertEqual(pending.status, 'failed')
        self.assertNotIn('private', pending.last_error)
        call_command('run_email_worker', once=True)
        pending.refresh_from_db()
        self.assertEqual(pending.status, 'sent')
        self.assertEqual(pending.attempts, 2)
        # An expired queued link must never be sent by the worker.
        expired = EmailNotification.all_companies.create(company=self.company, kind='password_reset',
            recipient=self.user.email, event_key='expired-reset', subject='Expired', text_body='expired link',
            expires_at=timezone.now()-timedelta(seconds=1))
        call_command('run_email_worker', once=True)
        expired.refresh_from_db()
        self.assertEqual(expired.status, 'cancelled')
        self.assertEqual(len(mail.outbox), 1)
