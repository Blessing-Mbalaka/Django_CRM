from unittest.mock import patch

from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from apps.companies.models import Company
from apps.companies.tenancy import company_context
from .company_login import SESSION_KEY
from .models import User
from .test_helpers import verified_user


@override_settings(ALLOWED_HOSTS=['testserver'], EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class CompanyEmailLoginTests(TestCase):
    password = 'Unique-Workspace-387!'

    @classmethod
    def setUpTestData(cls):
        cls.a = Company.objects.create(name='Email Alpha', slug='internal-alpha')
        cls.b = Company.objects.create(name='Email Bravo', slug='internal-bravo')
        with company_context(cls.a):
            cls.owner = verified_user(User.objects, username='same', email='shared@example.test', password=cls.password)
        with company_context(cls.b):
            cls.other = verified_user(User.objects, username='same', email='shared@example.test', password=cls.password)

    def sign_in(self, **extra):
        return self.client.post('/accounts/login/', {
            'username': 'SHARED@example.test', 'password': self.password, **extra})

    def test_public_forms_do_not_request_company_code_or_signup_username(self):
        for url in ['/accounts/login/', '/accounts/register/', '/accounts/password-reset/', '/accounts/verification-required/']:
            response = self.client.get(url)
            self.assertNotContains(response, 'Company code')
            self.assertNotContains(response, 'name="company"')
        self.assertNotContains(self.client.get('/accounts/register/'), 'name="username"')

    def test_registration_generates_internal_identity_and_nullable_matching_fields(self):
        with patch('apps.accounts.verification.request_verification'):
            response = self.client.post('/accounts/register/', {
                'company_name': 'Automatic Identity', 'email': 'new@example.test',
                'password1': self.password, 'password2': self.password})
        self.assertRedirects(response, '/accounts/verification-required/', fetch_redirect_response=False)
        user = User.all_companies.get(email='new@example.test')
        self.assertTrue(user.company.slug.startswith('company-'))
        self.assertTrue(user.username.startswith('owner-'))
        self.assertIsNone(user.company.latitude)
        self.assertIsNone(user.company.longitude)
        self.assertFalse(user.has_verified_access)

    def test_wrong_password_never_exposes_company_memberships(self):
        response = self.sign_in(password='wrong')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(SESSION_KEY, self.client.session)
        self.assertNotContains(response, self.a.name)

    def test_company_selection_is_required_and_never_stores_password(self):
        self.assertRedirects(self.sign_in(), '/accounts/select-company/', fetch_redirect_response=False)
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertNotIn(self.password, str(dict(self.client.session)))
        response = self.client.get('/accounts/select-company/')
        self.assertContains(response, self.a.name)
        self.assertContains(response, self.b.name)
        self.assertRedirects(self.client.post('/accounts/select-company/', {'account': self.other.pk}), '/academy/', fetch_redirect_response=False)
        self.assertEqual(self.client.session['_auth_user_id'], str(self.other.pk))
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_only_accounts_with_matching_password_are_eligible(self):
        self.other.set_password('Different-Secret-982!')
        self.other.save()
        self.assertEqual(self.sign_in().status_code, 302)
        self.assertEqual(self.client.session['_auth_user_id'], str(self.owner.pk))

    def test_unknown_account_cannot_be_selected(self):
        self.sign_in()
        response = self.client.post('/accounts/select-company/', {'account': 999999})
        self.assertEqual(response.status_code, 400)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_new_failed_login_cancels_previous_selection(self):
        self.sign_in()
        self.sign_in(password='wrong')
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_another_browser_cannot_use_pending_selection(self):
        self.sign_in()
        response = Client().post('/accounts/select-company/', {'account': self.owner.pk})
        self.assertEqual(response.url, '/accounts/login/')

    def test_selection_expires(self):
        self.sign_in()
        session = self.client.session
        session[SESSION_KEY] = {**session[SESSION_KEY], 'expires': 0}
        session.save()
        self.assertEqual(self.client.post('/accounts/select-company/', {'account': self.owner.pk}).url, '/accounts/login/')

    def test_password_change_invalidates_pending_selection(self):
        self.sign_in()
        self.owner.set_password('Replacement-Password-822!')
        self.owner.save()
        self.assertEqual(self.client.post('/accounts/select-company/', {'account': self.owner.pk}).status_code, 400)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_deactivation_invalidates_pending_selection(self):
        self.sign_in()
        self.a.is_active = False
        self.a.save()
        self.assertEqual(self.client.post('/accounts/select-company/', {'account': self.owner.pk}).status_code, 400)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_email_change_invalidates_pending_selection(self):
        self.sign_in()
        self.owner.email = 'changed@example.test'
        self.owner.save()
        self.assertEqual(self.client.post('/accounts/select-company/', {'account': self.owner.pk}).status_code, 400)

    def test_external_redirect_is_rejected_after_selection(self):
        self.sign_in(next='https://evil.example/')
        response = self.client.post('/accounts/select-company/', {'account': self.owner.pk})
        self.assertEqual(response.url, '/academy/')

    def test_local_redirect_is_preserved_after_selection(self):
        self.sign_in(next='/inventory/')
        self.assertEqual(self.client.post('/accounts/select-company/', {'account': self.owner.pk}).url, '/inventory/')

    def test_selection_requires_csrf(self):
        self.sign_in()
        strict_client = Client(enforce_csrf_checks=True)
        strict_client.cookies = self.client.cookies
        self.assertEqual(strict_client.post('/accounts/select-company/', {'account': self.owner.pk}).status_code, 403)

    def test_email_only_reset_sends_company_specific_links_without_codes(self):
        response = self.client.post('/accounts/password-reset/', {'email': self.owner.email})
        self.assertEqual(response.url, '/accounts/password-reset/sent/')
        self.assertEqual(len(mail.outbox), 2)
        self.assertTrue(any(self.a.name in message.body for message in mail.outbox))
        self.assertTrue(any(self.b.name in message.body for message in mail.outbox))
        for message in mail.outbox:
            self.assertNotIn('?company=', message.body)
            self.assertNotIn('internal-', message.body)

    def test_reset_token_selects_correct_tenant_and_cannot_be_reused(self):
        uid = urlsafe_base64_encode(force_bytes(self.other.pk))
        token = default_token_generator.make_token(self.other)
        response = self.client.get(f'/accounts/password-reset/{uid}/{token}/')
        self.assertEqual(response.status_code, 302)
        self.assertContains(self.client.get(response.url), 'new_password1')
        self.assertEqual(self.client.post(response.url, {'new_password1': 'Reset-New-527!', 'new_password2': 'Reset-New-527!'}).status_code, 302)
        self.other.refresh_from_db()
        self.owner.refresh_from_db()
        self.assertTrue(self.other.check_password('Reset-New-527!'))
        self.assertTrue(self.owner.check_password(self.password))
        self.assertFalse(default_token_generator.check_token(self.other, token))

    def test_unverified_login_still_requires_verification(self):
        self.owner.email_verified_at = None
        self.owner.save()
        self.other.set_password('Different-Password-923!')
        self.other.save()
        self.assertEqual(self.sign_in().url, '/accounts/verification-required/')
        self.assertNotIn('_auth_user_id', self.client.session)
