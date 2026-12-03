import re
from datetime import timedelta
from django.conf import settings
from django.core import mail
from django.test import TestCase,Client,override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.authtoken.models import Token
from apps.companies.models import Company,EmailNotification
from apps.companies.tenancy import company_context
from .models import User,EmailVerification,LoginAttempt
from .test_helpers import verified_user
from .verification import request_verification,find_challenge,confirm_verification


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',TESTING_NOTIFICATIONS=True,
                   TRANSACTIONAL_EMAILS_ENABLED=True,PUBLIC_APP_URL='https://suite.example.test')
class EmailVerificationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a=Company.objects.create(name='Verify Alpha',slug='verify-alpha')
        cls.b=Company.objects.create(name='Verify Bravo',slug='verify-bravo')
        with company_context(cls.a):
            cls.user=User.objects.create_user(username='owner',email='owner@example.test',password='Verify-Password-937!',role='admin')
        with company_context(cls.b):
            cls.other=User.objects.create_user(username='owner',email='owner@example.test',password='Verify-Password-937!',role='admin')

    def issue(self,user=None,force=False):
        with self.captureOnCommitCallbacks(execute=True):
            challenge=request_verification(user or self.user,origin=settings.PUBLIC_APP_URL,force=force)
        url=re.search(r'https://suite\.example\.test/accounts/verify-email/[^\s]+',mail.outbox[-1].body).group(0)
        return challenge,url,url.rstrip('/').split('/')[-1]

    def test_business_registration_queues_verification_and_never_signs_in(self):
        with self.captureOnCommitCallbacks(execute=True):
            response=self.client.post('/accounts/register/',{'company_name':'New Verify Business','company_code':'new-verify-business','username':'founder','email':'founder@example.test','password1':'Founder-Verify-937!','password2':'Founder-Verify-937!'})
        self.assertRedirects(response,'/accounts/verification-required/')
        self.assertNotIn('_auth_user_id',self.client.session)
        user=User.all_companies.get(email='founder@example.test')
        self.assertFalse(user.has_verified_access)
        self.assertEqual(len(mail.outbox),1)
        self.assertIn('Verify your email',mail.outbox[0].subject)
        self.assertNotIn('Founder-Verify-937!',mail.outbox[0].body)
        self.assertEqual(self.client.get('/academy/').status_code,302)

    def test_mentor_verification_is_separate_from_mentor_approval(self):
        with self.captureOnCommitCallbacks(execute=True):
            response=self.client.post('/accounts/mentors/register/',{'company_name':'Verify Practice','company_code':'verify-practice','username':'mentor','email':'mentor@example.test','password1':'Mentor-Verify-937!','password2':'Mentor-Verify-937!','expertise':'Finance','biography':'Business mentor','availability':'Weekdays'})
        self.assertRedirects(response,'/accounts/mentors/verification-required/')
        user=User.all_companies.get(email='mentor@example.test')
        token=re.search(r'/accounts/verify-email/([^/]+)/',mail.outbox[0].body).group(1)
        self.assertTrue(confirm_verification(token))
        user.refresh_from_db()
        self.assertTrue(user.email_is_verified)
        self.assertFalse(user.mentor_profile.is_approved)
        self.assertFalse(user.mentor_profile.is_active)

    def test_get_does_not_consume_link_post_is_single_use_and_enables_signin(self):
        challenge,url,token=self.issue()
        self.assertContains(self.client.get(url),'Verify my email')
        challenge.refresh_from_db()
        self.assertIsNone(challenge.consumed_at)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertContains(self.client.post(url),'Email verified')
        self.assertContains(self.client.post(url),'This link is unavailable')
        self.user.refresh_from_db()
        self.assertTrue(self.user.has_verified_access)
        self.assertEqual(self.client.post('/accounts/login/',{'company':self.a.slug,'username':'owner','password':'Verify-Password-937!'}).url,'/academy/')

    def test_unverified_login_has_notice_but_no_authenticated_session(self):
        response=self.client.post('/accounts/login/',{'company':self.a.slug,'username':'owner','password':'Verify-Password-937!'})
        self.assertRedirects(response,'/accounts/verification-required/')
        self.assertNotIn('_auth_user_id',self.client.session)
        self.assertNotContains(self.client.get(response.url),'owner@example.test')

    def test_unverified_session_and_token_cannot_access_apps_or_protected_accounts(self):
        self.client.force_login(self.user)
        self.assertRedirects(self.client.get('/accounts/team/'),'/accounts/verification-required/')
        token=Token.objects.create(user=self.user)
        api=Client(HTTP_AUTHORIZATION='Token '+token.key)
        for url in ('/api/v1/products/','/api/v1/academy/courses/','/api/v1/academy/mentorship-bookings/'):
            response=api.get(url)
            self.assertEqual(response.status_code,403)
            self.assertEqual(response.json()['code'],'email_verification_required')

    def test_superuser_has_no_verification_exception(self):
        self.user.is_superuser=True
        self.user.is_staff=True
        self.user.save()
        self.client.force_login(self.user)
        self.assertRedirects(self.client.get('/admin/'),'/accounts/verification-required/')

    def test_expired_tampered_and_wrong_company_links_fail(self):
        challenge,url,token=self.issue()
        self.assertContains(self.client.post(url.replace(token,token[:-1]+'!')),'This link is unavailable')
        EmailVerification.all_companies.filter(pk=challenge.pk).update(company=self.b)
        self.assertFalse(confirm_verification(token))
        EmailVerification.all_companies.filter(pk=challenge.pk).update(company=self.a,expires_at=timezone.now()-timedelta(seconds=1))
        self.assertFalse(confirm_verification(token))

    def test_email_change_invalidates_pending_token_and_revokes_verified_access(self):
        challenge,url,token=self.issue()
        self.user.email='changed@example.test'
        self.user.save(update_fields=['email'])
        self.assertFalse(confirm_verification(token))
        self.user.verified_email=self.user.email
        self.user.email_verified_at=timezone.now()
        self.user.save(update_fields=['verified_email','email_verified_at'])
        client=Client();client.force_login(self.user)
        api_token=Token.objects.create(user=self.user)
        self.user.email='changed-again@example.test'
        self.user.save(update_fields=['email'])
        self.assertFalse(self.user.has_verified_access)
        self.assertFalse(Token.objects.filter(key=api_token.key).exists())
        self.assertEqual(client.get('/academy/').status_code,302)

    def test_resend_rotates_token_and_has_account_cooldown(self):
        challenge,url,old=self.issue()
        self.assertIsNone(request_verification(self.user,origin=settings.PUBLIC_APP_URL))
        self.assertEqual(EmailVerification.all_companies.count(),1)
        second,new_url,new=self.issue(force=True)
        self.assertFalse(confirm_verification(old))
        self.assertTrue(confirm_verification(new))

    def test_resend_response_does_not_reveal_account_existence(self):
        with self.captureOnCommitCallbacks(execute=True):
            known=self.client.post('/accounts/verification-required/',{'company':self.a.slug,'username':'owner','email':self.user.email},follow=True)
        unknown=self.client.post('/accounts/verification-required/',{'company':self.a.slug,'username':'missing','email':'missing@example.test'},follow=True)
        phrase='If an eligible account matches, a verification email will be sent.'
        self.assertContains(known,phrase)
        self.assertContains(unknown,phrase)

    def test_ip_resend_and_registration_limits(self):
        import hashlib
        ip='127.0.0.1'
        for prefix,count in (('verification-resend:',20),('registration:',10)):
            key=hashlib.sha256((prefix+ip).encode()).hexdigest()
            LoginAttempt.objects.bulk_create([LoginAttempt(key=key) for _ in range(count)])
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post('/accounts/verification-required/',{'company':self.a.slug,'username':'owner','email':self.user.email})
        self.assertEqual(EmailVerification.all_companies.count(),0)
        response=self.client.post('/accounts/register/',{'company_name':'Limited','company_code':'limited','username':'founder','email':'founder@example.test','password1':'Founder-Limited-937!','password2':'Founder-Limited-937!'})
        self.assertEqual(response.status_code,429)

    def test_csrf_is_required_for_confirmation(self):
        _,url,_=self.issue()
        client=Client(enforce_csrf_checks=True)
        client.get(url)
        self.assertEqual(client.post(url).status_code,403)

    def test_hash_only_challenge_and_sent_outbox_does_not_retain_link(self):
        challenge,url,token=self.issue()
        self.assertNotIn(token,challenge.token_hash)
        notification=EmailNotification.all_companies.get(kind='email_verification')
        self.assertNotIn(token,notification.html_body)
        self.assertNotIn(token,notification.text_body)

    def test_password_reset_does_not_verify_email(self):
        self.client.post('/accounts/password-reset/',{'company':self.a.slug,'email':self.user.email})
        self.user.refresh_from_db()
        self.assertFalse(self.user.email_is_verified)

    def test_deactivated_company_is_never_unlocked_by_verification(self):
        _,url,token=self.issue()
        self.a.is_active=False;self.a.save()
        self.assertFalse(confirm_verification(token))
        response=self.client.post('/accounts/login/',{'company':self.a.slug,'username':'owner','password':'Verify-Password-937!'})
        self.assertRedirects(response,'/accounts/company-deactivated/')


from django.test import TransactionTestCase
from django.db import connection
from django.db.migrations.executor import MigrationExecutor


class ExistingAccountVerificationMigrationTests(TransactionTestCase):
    def test_existing_populated_and_blank_email_accounts_stay_unverified(self):
        previous=('accounts','0005_loginattempt_user_session_version')
        current=('accounts','0011_backfill_mentor_identities')
        executor=MigrationExecutor(connection)
        executor.migrate([previous])
        try:
            historical=executor.loader.project_state([previous]).apps
            historical.get_model('companies','Company').objects.get_or_create(pk=1,defaults={'name':'Original','slug':'original','is_original':True})
            old_user=historical.get_model('accounts','User')
            ids=[]
            for username,email in [('legacy-populated','legacy@example.test'),('legacy-blank','')]:
                row=old_user.objects.create(username=username,email=email,company_id=1,is_active=True,is_staff=True,is_superuser=True)
                ids.append(row.pk)
            executor=MigrationExecutor(connection)
            executor.migrate([current])
            for pk in ids:
                user=User.all_companies.get(pk=pk)
                self.assertEqual(user.verified_email,'')
                self.assertIsNone(user.email_verified_at)
                self.assertFalse(user.has_verified_access)
                client=Client();client.force_login(user)
                self.assertEqual(client.get('/academy/').url,'/accounts/verification-required/')
                token=Token.objects.create(user=user)
                self.assertEqual(Client(HTTP_AUTHORIZATION='Token '+token.key).get('/api/v1/products/').status_code,403)
        finally:
            MigrationExecutor(connection).migrate([current])
