from apps.accounts.test_helpers import verified_user
from django.test import TestCase, Client, RequestFactory, override_settings
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework.authtoken.models import Token
from apps.companies.models import Company
from apps.companies.tenancy import company_context
from apps.academy.models import MentorProfile
from .models import User, LoginAttempt


@override_settings(ALLOWED_HOSTS=['testserver'])
class AccountSecurityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = Company.objects.create(name='Security Alpha', slug='security-alpha')
        cls.b = Company.objects.create(name='Security Bravo', slug='security-bravo')
        with company_context(cls.a):
            cls.admin = verified_user(User.objects,username='owner', password='Real-Password-932!', role='admin')
            cls.member = verified_user(User.objects,username='member', password='Real-Password-932!')
        with company_context(cls.b):
            cls.other = verified_user(User.objects,username='member', password='Real-Password-932!', role='admin')

    def test_deactivation_revokes_tokens_and_sessions_after_reactivation(self):
        member_client = Client()
        member_client.force_login(self.member)
        token = Token.objects.create(user=self.member)
        self.client.force_login(self.admin)
        url = f'/accounts/team/{self.member.pk}/status/'
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, {'action': 'deactivate'}).status_code, 302)
        self.assertFalse(Token.objects.filter(key=token.key).exists())
        self.client.post(url, {'action': 'activate'})
        self.assertEqual(member_client.get('/academy/').status_code, 302)
        self.assertEqual(member_client.post('/accounts/login/', {'company': self.a.slug, 'username': 'member', 'password': 'Real-Password-932!'}).status_code, 302)

    def test_cannot_change_another_business_or_self(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(f'/accounts/team/{self.other.pk}/status/?company={self.b.slug}', {'action': 'deactivate'}).status_code, 404)
        self.client.post(f'/accounts/team/{self.admin.pk}/status/', {'action': 'deactivate'})
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)
        self.client.force_login(self.member)
        self.assertEqual(self.client.get('/accounts/team/').status_code, 403)

    def test_login_throttle_is_shared_and_has_retry_header(self):
        from .security import keys
        data = {'company': self.a.slug, 'username': 'member', 'password': 'wrong'}
        request = RequestFactory().post('/accounts/login/', data)
        LoginAttempt.objects.bulk_create([LoginAttempt(key=keys(request)[0]) for _ in range(10)])
        response = self.client.post('/accounts/login/', data)
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response['Retry-After'], '900')

    def test_shared_demo_password_is_rejected(self):
        with company_context(self.a):
            verified_user(User.objects,username='old-demo', password='JBS@2026!')
        self.client.post('/accounts/login/', {'company': self.a.slug, 'username': 'old-demo', 'password': 'JBS@2026!'})
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_mentor_signup_is_pending_and_cannot_manage_academy(self):
        response = self.client.post('/accounts/mentors/register/', {'company_name': 'Mentor practice', 'company_code': 'mentor-practice', 'username': 'mentor', 'email': 'mentor@example.test', 'password1': 'Unique-Mentor-951!', 'password2': 'Unique-Mentor-951!', 'expertise': 'Finance', 'biography': 'Business finance mentor', 'availability': 'Weekdays'})
        self.assertEqual(response.status_code, 302, response.content)
        mentor = MentorProfile.objects.get(user__email='mentor@example.test')
        self.assertFalse(mentor.is_approved)
        self.assertFalse(mentor.is_active)
        self.assertEqual(mentor.user.role, 'staff')
        self.assertEqual(self.client.get(reverse('academy-manage-mentor-list')).status_code, 403)

    def test_directory_requires_approval_visibility_and_active_account(self):
        mentor = MentorProfile.objects.create(user=self.member, expertise='Finance', is_active=True)
        api = APIClient()
        api.force_authenticate(self.admin)
        self.assertNotContains(api.get('/api/v1/academy/mentors/'), 'Finance')
        mentor.is_approved = True
        mentor.save()
        self.assertContains(api.get('/api/v1/academy/mentors/'), 'Finance')
        self.member.is_active = False
        self.member.save()
        self.assertNotContains(api.get('/api/v1/academy/mentors/'), 'Finance')

    def test_company_admin_cannot_manage_global_content(self):
        self.client.force_login(self.admin)
        for entity in ('course-category', 'course-level', 'path', 'course', 'module', 'resource-category', 'resource', 'diagnostic-category', 'diagnostic', 'diagnostic-question', 'diagnostic-option', 'diagnostic-recommendation', 'opportunity-category', 'funding', 'event-category', 'event', 'mentor', 'forum-category', 'forum-post'):
            url = reverse(f'academy-manage-{entity}-list')
            self.assertEqual(self.client.get(url + '?company=original').status_code, 403, entity)
            self.assertEqual(self.client.post(url, {}).status_code, 403, entity)

    def test_csrf_is_required_for_account_status(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        self.assertEqual(client.post(f'/accounts/team/{self.member.pk}/status/', {'action': 'deactivate'}).status_code, 403)

    def test_platform_admin_can_disable_business_account(self):
        with company_context(1):
            platform = verified_user(User.objects,username='platform', password='Secure-platform-982!', role='admin')
        self.client.force_login(platform)
        self.assertContains(self.client.get('/accounts/platform-users/'), 'security-bravo')
        self.assertEqual(self.client.post(f'/accounts/team/{self.other.pk}/status/', {'action': 'deactivate'}).status_code, 302)
        self.other.refresh_from_db()
        self.assertFalse(self.other.is_active)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get('/accounts/platform-users/').status_code, 403)

    def test_director_cannot_promote_self_through_staff_editor(self):
        self.member.role = 'director'
        self.member.save()
        self.client.force_login(self.member)
        self.client.post(reverse('staff:edit', args=[self.member.pk]), {'first_name': 'Director', 'role': 'admin', 'is_active': 'on'})
        self.member.refresh_from_db()
        self.assertEqual(self.member.role, 'director')

    def test_platform_reviews_mentor_instead_of_creating_or_reassigning(self):
        with company_context(1):
            platform = verified_user(User.objects,username='reviewer', password='Secure-platform-982!', role='admin')
        mentor = MentorProfile.objects.create(user=self.member, expertise='Finance')
        self.client.force_login(platform)
        url = reverse('academy-manage-mentor-list')
        self.assertEqual(self.client.post(url, {'user': self.other.pk, 'expertise': 'Forged'}).status_code, 405)
        detail = reverse('academy-manage-mentor-detail', args=[mentor.pk])
        response = self.client.patch(detail, data='{"is_approved": true, "is_active": true}', content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content)
        self.client.patch(detail, data='{"user": %d}' % self.other.pk, content_type='application/json')
        mentor.refresh_from_db()
        self.assertTrue(mentor.is_approved)
        self.assertEqual(mentor.user_id, self.member.pk)

    def test_platform_removal_preserves_other_business_mentor_bookings(self):
        from apps.academy.models import MentorshipBooking
        with company_context(1):
            platform = verified_user(User.objects,username='removal-reviewer', password='Secure-platform-982!', role='admin')
            mentor = MentorProfile.objects.create(user=platform, expertise='Finance', is_approved=True, is_active=True)
        with company_context(self.b):
            booking = MentorshipBooking.objects.create(learner=self.other, mentor=mentor, topic='Growth')
        self.client.force_login(platform)
        response = self.client.delete(reverse('academy-manage-mentor-detail', args=[mentor.pk]))
        self.assertEqual(response.status_code, 200, response.content)
        mentor.refresh_from_db()
        self.assertFalse(mentor.is_active)
        self.assertTrue(MentorshipBooking.all_companies.filter(pk=booking.pk).exists())
