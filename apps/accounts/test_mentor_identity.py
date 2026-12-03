import re
from django.core import mail
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings, Client
from django.utils.http import urlsafe_base64_encode
from django.utils.encoding import force_bytes
from django.contrib.auth.tokens import default_token_generator
from apps.companies.models import Company
from apps.companies.tenancy import company_context
from apps.academy.models import MentorProfile
from .models import User, MentorIdentity, LoginAttempt
from .test_helpers import verified_user
from .forms import ProfileUpdateForm


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    TESTING_NOTIFICATIONS=True,TRANSACTIONAL_EMAILS_ENABLED=True,PUBLIC_APP_URL='https://suite.example.test')
class MentorIdentityTests(TestCase):
    password = 'Mentor-Identity-947!'

    @classmethod
    def setUpTestData(cls):
        cls.practice = Company.objects.create(name='Independent Mentor',slug='legacy-practice')
        cls.business = Company.objects.create(name='Learner Business',slug='learner-business')
        with company_context(cls.practice):
            cls.mentor = verified_user(User.objects, username='old.mentor',email='mentor@example.test',password=cls.password)
        cls.profile = MentorProfile.objects.create(user=cls.mentor,expertise='Finance')
        with company_context(cls.business):
            cls.staff = verified_user(User.objects,username='mentor',email='mentor@example.test',password=cls.password)

    def login(self, email='mentor@example.test', **extra):
        return self.client.post('/accounts/mentors/login/',{'username':email,'password':self.password,**extra})

    def test_signup_has_no_code_or_username_and_stays_unverified(self):
        page=self.client.get('/accounts/mentors/register/')
        self.assertNotContains(page,'name="company_code"')
        self.assertNotContains(page,'name="username"')
        with self.captureOnCommitCallbacks(execute=True):
            response=self.client.post('/accounts/mentors/register/',{
                'email':'new.mentor@example.test','first_name':'Nandi',
                'password1':self.password,'password2':self.password,
                'expertise':'Strategy','biography':'Independent mentor',
                'company_code':self.business.slug})
        self.assertRedirects(response,'/accounts/mentors/verification-required/')
        new=User.all_companies.get(email='new.mentor@example.test')
        self.assertNotEqual(new.company_id,self.business.pk)
        self.assertTrue(new.company.slug.startswith('mentor-'))
        self.assertEqual(new.role,'staff')
        self.assertFalse(new.has_verified_access)
        self.assertFalse(new.mentor_profile.is_approved)
        self.assertFalse(new.mentor_profile.is_active)
        self.assertNotIn('_auth_user_id',self.client.session)
        self.assertEqual(MentorIdentity.all_companies.get(user=new).email,new.email)
        self.assertNotIn(new.company.slug,mail.outbox[-1].body)
        token=re.search(r'/accounts/verify-email/([^/]+)/',mail.outbox[-1].body).group(1)
        self.assertContains(self.client.post('/accounts/verify-email/'+token+'/'),'email and password')
        self.assertEqual(self.client.post('/accounts/mentors/login/',{'username':new.email,'password':self.password}).url,'/academy/')
        new.refresh_from_db()
        self.assertFalse(new.mentor_profile.is_approved)
        self.assertEqual(self.client.get('/accounts/team/').status_code,403)

    def test_email_login_finds_legacy_mentor_and_ignores_company_query(self):
        response=self.login(email='MENTOR@example.test',company=self.business.slug)
        self.assertRedirects(response,'/academy/')
        self.assertEqual(int(self.client.session['_auth_user_id']),self.mentor.pk)
        self.assertNotContains(self.client.get('/accounts/mentors/login/'), 'name="company"',status_code=302)

    def test_business_user_cannot_use_mentor_login(self):
        self.profile.delete()
        self.assertEqual(self.login().status_code,200)
        self.assertNotIn('_auth_user_id',self.client.session)

    def test_unverified_mentor_is_blocked_and_resend_is_email_only(self):
        self.mentor.email_verified_at=None
        self.mentor.save(update_fields=['email_verified_at'])
        self.assertRedirects(self.login(),'/accounts/mentors/verification-required/')
        self.assertNotIn('_auth_user_id',self.client.session)
        self.assertNotContains(self.client.get('/accounts/mentors/verification-required/'),'name="company"')
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post('/accounts/mentors/verification-required/',{'email':self.mentor.email})
        self.assertEqual(len(mail.outbox),1)
        self.assertNotIn(self.practice.slug,mail.outbox[0].body)

    def test_duplicate_mentor_email_is_rejected_case_insensitively(self):
        response=self.client.post('/accounts/mentors/register/',{'email':'MENTOR@example.test',
            'password1':self.password,'password2':self.password,'expertise':'Finance','biography':'Mentor'})
        self.assertContains(response,'A mentor account already uses this email')
        self.assertEqual(MentorProfile.objects.count(),1)

    def test_ambiguous_legacy_email_never_selects_arbitrary_user(self):
        MentorProfile.objects.create(user=self.staff,expertise='Strategy')
        self.assertEqual(self.login().status_code,200)
        self.assertNotIn('_auth_user_id',self.client.session)
        self.client.post('/accounts/mentors/password-reset/',{'email':self.mentor.email})
        self.assertEqual(len(mail.outbox),0)

    def test_wrong_password_and_inactive_accounts_remain_blocked(self):
        self.assertEqual(self.client.post('/accounts/mentors/login/',{'username':self.mentor.email,'password':'wrong'}).status_code,200)
        self.assertNotIn('_auth_user_id',self.client.session)
        self.mentor.is_active=False;self.mentor.save(update_fields=['is_active'])
        self.assertEqual(self.login().status_code,200)
        self.assertNotIn('_auth_user_id',self.client.session)

    def test_deactivated_practice_redirects(self):
        self.practice.is_active=False;self.practice.save()
        self.assertRedirects(self.login(),'/accounts/company-deactivated/')

    def test_throttle_page_uses_email_only_form(self):
        from .security import keys
        from django.test import RequestFactory
        request=RequestFactory().post('/accounts/mentors/login/',{'username':self.mentor.email})
        LoginAttempt.objects.bulk_create([LoginAttempt(key=keys(request)[0]) for _ in range(10)])
        response=self.login()
        self.assertContains(response,'Too many sign-in attempts',status_code=429)
        self.assertNotContains(response,'name="company"',status_code=429)

    def test_password_reset_targets_only_mentor_and_does_not_verify(self):
        self.mentor.email_verified_at=None;self.mentor.save(update_fields=['email_verified_at'])
        response=self.client.post('/accounts/mentors/password-reset/',{'email':self.mentor.email})
        self.assertRedirects(response,'/accounts/mentors/password-reset/sent/')
        self.assertEqual(len(mail.outbox),1)
        self.assertNotIn('company=',mail.outbox[0].body)
        path=re.search(r'https://suite.example.test(/accounts/mentors/password-reset/[^\s]+)',mail.outbox[0].body).group(1)
        response=self.client.get(path)
        self.assertEqual(response.status_code,302)
        response=self.client.post(response.url,{'new_password1':'New-Mentor-947!','new_password2':'New-Mentor-947!'})
        self.assertRedirects(response,'/accounts/mentors/password-reset/complete/')
        self.mentor.refresh_from_db();self.staff.refresh_from_db()
        self.assertTrue(self.mentor.check_password('New-Mentor-947!'))
        self.assertTrue(self.staff.check_password(self.password))
        self.assertFalse(self.mentor.email_is_verified)
        self.assertEqual(self.client.get(path).status_code,200)
        self.assertNotContains(self.client.get(path),'name="new_password1"')

    def test_mentor_reset_endpoint_rejects_business_tokens(self):
        uid=urlsafe_base64_encode(force_bytes(self.staff.pk))
        token=default_token_generator.make_token(self.staff)
        self.assertEqual(self.client.get(f'/accounts/mentors/password-reset/{uid}/{token}/').status_code,404)

    def test_profile_email_change_is_unique_and_revokes_access(self):
        with company_context(self.business):
            other=verified_user(User.objects,username='other',email='other@example.test',password=self.password)
        MentorProfile.objects.create(user=other,expertise='Operations')
        form=ProfileUpdateForm(data={'email':'OTHER@example.test'},instance=self.mentor)
        self.assertFalse(form.is_valid())
        self.assertIn('email',form.errors)
        self.mentor.refresh_from_db()
        self.mentor.email='changed@example.test';self.mentor.save(update_fields=['email'])
        self.assertFalse(self.mentor.email_is_verified)
        self.assertEqual(MentorIdentity.all_companies.get(user=self.mentor).email,'changed@example.test')

    def test_approved_directory_stays_shared_across_companies(self):
        self.profile.is_approved=True;self.profile.is_active=True
        self.profile.save()
        self.client.force_login(self.staff)
        response=self.client.get('/api/v1/academy/mentors/')
        self.assertEqual(response.status_code,200)
        rows=response.json();rows=rows.get('results',[]) if isinstance(rows,dict) else rows
        self.assertIn(self.profile.pk,[row['id'] for row in rows])

    def test_login_requires_csrf(self):
        client=Client(enforce_csrf_checks=True)
        self.assertEqual(client.post('/accounts/mentors/login/',{'username':self.mentor.email,'password':self.password}).status_code,403)
