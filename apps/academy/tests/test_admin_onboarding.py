from datetime import timedelta
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from apps.accounts.models import User
from apps.accounts.test_helpers import verified_user
from apps.academy.models import MentorInvitation, MentorProfile
from apps.companies.models import Company, EmailNotification


@override_settings(EMAIL_DELIVERY_ASYNC=True, PUBLIC_APP_URL='https://sme-companion.example.test')
class AdministrationOnboardingTests(TestCase):
    base = '/api/v1/academy/manage/mentors/'

    def setUp(self):
        platform = Company.objects.create(name='Platform', slug='onboarding-platform', is_original=True)
        business = Company.objects.create(name='Business', slug='onboarding-business')
        self.admin = verified_user(User.objects, company=platform, username='platform-owner', role='admin')
        self.owner = verified_user(User.objects, company=business, username='company-owner', role='admin')
        self.client.force_login(self.admin)

    def test_admin_adds_mentor_without_password_or_automatic_approval(self):
        response = self.client.post(self.base+'invite/', {'name':'New Mentor', 'email':'new.mentor@example.test','biography':'Business mentoring'}, content_type='application/json')
        self.assertEqual(response.status_code, 201, response.content)
        invitation = MentorInvitation.objects.get()
        self.assertEqual(invitation.invited_by, self.admin)
        self.assertEqual(invitation.status, 'pending')
        self.assertFalse(MentorProfile.objects.exists())
        email = EmailNotification.all_companies.get()
        self.assertEqual(email.status, 'pending')
        self.assertIn('https://sme-companion.example.test/accounts/', email.text_body)
        self.assertEqual(self.client.post(self.base+'invite/', {'name':'Duplicate','email':invitation.email}, content_type='application/json').status_code, 400)
        self.assertEqual(EmailNotification.all_companies.count(), 1)

    def test_company_admin_and_staff_cannot_manage_mentors(self):
        self.client.force_login(self.owner)
        for action in ('invite/', 'import-csv/', 'resend-invitation/'):
            self.assertEqual(self.client.post(self.base+action, {}, content_type='application/json').status_code, 403)
        self.assertEqual(self.client.get(self.base+'onboarding/').status_code, 403)
        self.assertFalse(MentorInvitation.objects.exists())

    def test_csv_is_atomic_and_resend_invalidates_old_link(self):
        bad = SimpleUploadedFile('bad.csv', b'name,email\nFirst,first@example.test\nBroken,not-an-email\n')
        self.assertEqual(self.client.post(self.base+'import-csv/', {'file':bad}).status_code, 400)
        self.assertFalse(MentorInvitation.objects.exists())
        good = SimpleUploadedFile('good.csv', b'name,email\nFirst,first@example.test\nSecond,second@example.test\n')
        self.assertEqual(self.client.post(self.base+'import-csv/', {'file':good}).status_code, 201)
        invitation = MentorInvitation.objects.first()
        old = invitation.token
        EmailNotification.all_companies.update(created_at=timezone.now()-timedelta(minutes=2))
        self.assertEqual(self.client.post(self.base+'resend-invitation/', {'invitation_id':invitation.pk}, content_type='application/json').status_code, 200)
        invitation.refresh_from_db()
        self.assertNotEqual(invitation.token, old)
        self.assertEqual(self.client.get('/accounts/mentors/invitations/'+str(old)+'/').status_code, 404)
        self.assertEqual(self.client.post(self.base+'resend-invitation/', {'invitation_id':invitation.pk}, content_type='application/json').status_code, 400)

    def test_navigation_keeps_community_and_moves_mentor_controls(self):
        response = self.client.get('/academy/')
        self.assertContains(response, '<span>Administration</span>', html=True)
        self.assertNotContains(response, '<span>Mentorship</span>', html=True)
        self.assertContains(response, 'data-route="community"')
        self.client.force_login(self.owner)
        response = self.client.get('/academy/')
        self.assertNotContains(response, 'data-route="manage"')
        self.assertContains(response, '<span>Mentorship</span>', html=True)
