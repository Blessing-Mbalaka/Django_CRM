from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.core import mail, signing
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction, IntegrityError
from django.test import TestCase, Client, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.forms import CompanyRegistrationForm, MentorRegistrationForm
from apps.accounts.models import User
from apps.accounts.test_helpers import verified_user
from apps.companies.models import Company, EmailNotification
from apps.companies.tenancy import company_context
from apps.academy.models import MentorProfile, MentorMatchingWeights, MentorApproach, MentorInvitation
from apps.academy.matching import (calculate_compatibility, semantic_similarity, location_similarity,
    distance_km, recommend_mentors, approach_mentor, respond_approach, select_mentor, MatchingUnavailable)
from apps.academy.matching_forms import SMEProfileForm, MentorMatchingProfileForm, MatchingWeightsForm
from apps.academy.mentor_invitations import invite_mentor


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', TESTING_NOTIFICATIONS=True,
                   TRANSACTIONAL_EMAILS_ENABLED=True, PUBLIC_APP_URL='http://testserver',
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class MentorMatchingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.company = Company.objects.create(name='Matching SME', slug='matching-sme', industry='Finance', interests='Cash flow', location='Centurion', latitude=-25.86, longitude=28.19)
        cls.other = Company.objects.create(name='Other SME', slug='matching-other', industry='Finance', interests='Cash flow', location='Centurion')
        cls.platform = Company.objects.create(name='Platform', slug='matching-platform', is_original=True)
        cls.practice = Company.objects.create(name='Mentor practice', slug='matching-practice')
        with company_context(cls.company):
            cls.owner = verified_user(User.objects, username='owner', role='admin')
            cls.employee = verified_user(User.objects, username='employee', role='staff')
        with company_context(cls.other):
            cls.other_owner = verified_user(User.objects, username='other', role='admin')
        with company_context(cls.platform):
            cls.admin = verified_user(User.objects, username='platform', role='admin')
        with company_context(cls.practice):
            cls.mentor_user = verified_user(User.objects, username='mentor', first_name='First mentor')
            cls.second_user = verified_user(User.objects, username='second', first_name='Second mentor')
        cls.mentor = MentorProfile.objects.create(user=cls.mentor_user, expertise='Cash flow', technical_expertise='Cash flow', industry_sector='Finance', location='Centurion', latitude=-25.86, longitude=28.19, is_active=True, is_approved=True)
        cls.second = MentorProfile.objects.create(user=cls.second_user, expertise='Cash flow', technical_expertise='Cash flow', industry_sector='Finance', location='Centurion', is_active=True, is_approved=True)

    def setUp(self):
        cache.clear()

    def client_for(self, user):
        client = Client()
        client.force_login(user)
        return client

    def approved(self, mentor=None, company=None, owner=None):
        approach = approach_mentor(company or self.company, (mentor or self.mentor).pk, owner or self.owner)
        respond_approach(approach.pk, (mentor or self.mentor).user, True)
        approach.refresh_from_db()
        return approach

    def test_source_default_formula_and_reason(self):
        with patch('apps.academy.matching.semantic_similarity', side_effect=[0.8, 0.5]):
            result = calculate_compatibility(self.mentor, self.company)
        self.assertEqual(result['score'], 72)
        self.assertIn('Industry sector similarity: 80.00%', result['reason'])
        self.assertEqual(result['distance_km'], 0)

    def test_admin_weights_change_calculation(self):
        form = MatchingWeightsForm({'sector': .2, 'expertise': .3, 'location': .5})
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        with patch('apps.academy.matching.semantic_similarity', side_effect=[0.8, 0.5]):
            self.assertEqual(calculate_compatibility(self.mentor, self.company)['score'], 81)

    def test_invalid_weights_rejected(self):
        for data in ({'sector': .8, 'expertise': .8, 'location': 0}, {'sector': -1, 'expertise': 1, 'location': 1}):
            self.assertFalse(MatchingWeightsForm(data).is_valid())

    def test_academic_uses_discipline(self):
        self.mentor.mentor_type = 'academic'
        self.mentor.academic_discipline = 'Economics'
        with patch('apps.academy.matching.semantic_similarity', return_value=.5) as compare:
            result = calculate_compatibility(self.mentor, self.company)
        self.assertEqual(compare.call_args_list[0].args, ('Economics', 'Finance'))
        self.assertIn('Academic discipline', result['reason'])

    def test_missing_and_none_texts_score_zero_without_loading_model(self):
        blank = Company(industry='', interests='none', location='None')
        with patch('apps.academy.matching.get_model') as model:
            self.assertEqual(calculate_compatibility(self.mentor, blank)['score'], 0)
        model.assert_not_called()
        self.assertEqual(location_similarity('  CENTURION ', 'centurion'), 1)
        self.assertEqual(semantic_similarity('Finance', 'finance'), 1)

    def test_cosine_similarity_and_clamping_use_embeddings(self):
        with patch('apps.academy.matching.get_model') as model:
            model.return_value.encode.return_value = [[1., 0.], [.6, .8]]
            self.assertAlmostEqual(semantic_similarity('Business', 'Management'), .6)
            model.return_value.encode.return_value = [[1., 0.], [-1., 0.]]
            self.assertEqual(semantic_similarity('Business', 'Management'), 0)

    def test_haversine_known_distance_and_missing_coordinates(self):
        self.assertAlmostEqual(distance_km(SimpleNamespace(latitude=0, longitude=0), SimpleNamespace(latitude=0, longitude=1)), 111.2, places=1)
        self.assertIsNone(distance_km(self.mentor, self.other))

    def test_ranking_distance_filter_and_unknown_locations(self):
        results = recommend_mentors(self.company)
        self.assertEqual([row['mentor'].pk for row in results], [self.mentor.pk, self.second.pk])
        self.assertEqual([row['mentor'].pk for row in recommend_mentors(self.company, max_distance=1)], [self.mentor.pk])
        self.assertEqual(recommend_mentors(self.company, nearest=True)[0]['mentor'], self.mentor)

    def test_top_three_each_category_and_approval_filter(self):
        for index in range(4):
            with company_context(self.practice):
                user = verified_user(User.objects, username=f'academic-{index}')
            MentorProfile.objects.create(user=user, mentor_type='academic', expertise='Cash flow', academic_discipline='Finance', location='Centurion', is_active=True, is_approved=True)
        self.assertEqual(len(recommend_mentors(self.company)), 5)
        self.second.is_approved = False
        self.second.save(update_fields=['is_approved'])
        self.assertEqual(len(recommend_mentors(self.company)), 4)

    def test_approach_is_idempotent(self):
        first = approach_mentor(self.company, self.mentor.pk, self.owner)
        second = approach_mentor(self.company, self.mentor.pk, self.owner)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(EmailNotification.all_companies.filter(kind='mentor_matching').count(), 2)

    def test_multiple_approaches_one_assignment_and_notifications(self):
        first = self.approved()
        second = self.approved(self.second)
        competing = self.approved(company=self.other, owner=self.other_owner)
        with self.captureOnCommitCallbacks(execute=True):
            selected = select_mentor(first.pk, self.company)
        self.assertEqual(selected.status, 'assigned')
        second.refresh_from_db(); competing.refresh_from_db()
        self.assertEqual(second.status, 'not_selected')
        self.assertEqual(competing.status, 'not_selected')
        self.assertEqual(len(mail.outbox), 6)
        self.assertTrue(any('now tied' in message.body for message in mail.outbox))
        self.assertTrue(any('approach is closed' in message.body for message in mail.outbox))
        with self.assertRaises(ValidationError):
            select_mentor(second.pk, self.company)
        self.assertNotIn(self.mentor, [r['mentor'] for r in recommend_mentors(self.other)])

    def test_cannot_assign_pending_or_approach_after_assignment(self):
        pending = approach_mentor(self.company, self.mentor.pk, self.owner)
        with self.assertRaises(ValidationError):
            select_mentor(pending.pk, self.company)
        respond_approach(pending.pk, self.mentor_user, True)
        select_mentor(pending.pk, self.company)
        with self.assertRaises(ValidationError):
            approach_mentor(self.company, self.second.pk, self.owner)

    def test_database_constraints_block_double_assignments(self):
        first = self.approved()
        select_mentor(first.pk, self.company)
        for company, mentor, owner in [(self.company, self.second, self.owner), (self.other, self.mentor, self.other_owner)]:
            with self.assertRaises(IntegrityError), transaction.atomic():
                MentorApproach.objects.create(company=company, mentor=mentor, requested_by=owner, status='assigned')

    def test_wrong_mentor_cannot_respond_or_replay(self):
        pending = approach_mentor(self.company, self.mentor.pk, self.owner)
        with self.assertRaises(ValidationError):
            respond_approach(pending.pk, self.second_user, True)
        respond_approach(pending.pk, self.mentor_user, False)
        pending.refresh_from_db()
        self.assertEqual(pending.status, 'rejected')
        with self.assertRaises(ValidationError):
            respond_approach(pending.pk, self.mentor_user, True)

    def registration_data(self, **extra):
        return {'company_name': 'Signup SME', 'company_code': 'signup-sme', 'username': 'signup', 'email': 'signup@example.test',
                'password1': 'Matching-Good-789!', 'password2': 'Matching-Good-789!', **extra}

    def test_sme_signup_allows_empty_matching_fields_and_persists_nulls(self):
        response = self.client.post(reverse('accounts:register'), self.registration_data())
        self.assertEqual(response.status_code, 302)
        company = Company.objects.get(name='Signup SME')
        self.assertIsNone(company.latitude)
        self.assertIsNone(company.years_of_operation)
        self.assertEqual(company.interests, '')

    def test_signup_persists_matching_inputs_and_calculates_score(self):
        response = self.client.post(reverse('accounts:register'), self.registration_data(industry='Finance', interests='Cash flow', location='Centurion', years_of_operation='3', latitude='-25.86', longitude='28.19'))
        self.assertEqual(response.status_code, 302)
        company = Company.objects.get(name='Signup SME')
        self.assertEqual(company.years_of_operation, 3)
        self.assertEqual(calculate_compatibility(self.mentor, company)['score'], 100)

    def test_signup_validates_coordinate_pair_ranges_and_years(self):
        for extra in ({'latitude': -25}, {'longitude': 28}, {'latitude': 91, 'longitude': 28}, {'latitude': 0, 'longitude': 181}, {'years_of_operation': -1}, {'latitude': 'nan', 'longitude': 0}):
            form = CompanyRegistrationForm(self.registration_data(**extra))
            self.assertFalse(form.is_valid(), extra)

    def test_mentor_signup_persists_matching_inputs(self):
        data = self.registration_data(email='newmentor@example.test', expertise='Cash flow', biography='Finance mentor', mentor_type='academic', academic_discipline='Finance', technical_expertise='Cash flow', years_of_experience=8, location='Centurion', latitude=-25.86, longitude=28.19)
        response = self.client.post(reverse('accounts:mentor_register'), data)
        self.assertEqual(response.status_code, 302)
        mentor = MentorProfile.objects.get(user__email=data['email'])
        self.assertEqual(mentor.mentor_type, 'academic')
        self.assertEqual(mentor.years_of_experience, 8)
        self.assertEqual(calculate_compatibility(mentor, self.company)['score'], 100)
        self.assertFalse(mentor.is_approved)

    def test_profile_edit_validates_and_persists_location(self):
        form = SMEProfileForm({'industry': 'Finance', 'latitude': 0, 'longitude': 0}, instance=self.company)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().latitude, 0)
        form = MentorMatchingProfileForm({'expertise': 'Cash flow', 'mentor_type': 'industry', 'latitude': -91, 'longitude': 28}, instance=self.mentor)
        self.assertFalse(form.is_valid())

    def test_company_and_mentor_pages_render(self):
        for user in (self.owner, self.admin, self.mentor_user):
            client = self.client_for(user)
            self.assertContains(client.get(reverse('academy:mentor_matching')), 'Mentorship')
        response = self.client_for(self.owner).get(reverse('academy:mentor_matching_profile', args=[self.mentor.pk]))
        self.assertContains(response, 'Biography')
        self.assertContains(self.client.get(reverse('accounts:register')), 'matching-location-map')

    def test_staff_cannot_approach_or_edit_company_or_weights(self):
        client = self.client_for(self.employee)
        url = reverse('academy:mentor_matching')
        self.assertEqual(client.post(url, {'action': 'approach', 'mentor': self.mentor.pk}).status_code, 403)
        self.assertEqual(client.post(url, {'action': 'weights', 'sector': 1, 'expertise': 0, 'location': 0}).status_code, 403)
        self.assertEqual(client.post(reverse('academy:sme_matching_profile'), {'industry': 'Changed'}).status_code, 403)

    def test_cross_tenant_company_parameter_cannot_select_other_sme(self):
        approach = self.approved()
        client = self.client_for(self.other_owner)
        response = client.post(reverse('academy:mentor_matching')+f'?company={self.company.pk}', {'action': 'select', 'approach': approach.pk})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(MentorApproach.objects.get(pk=approach.pk).status, 'approved')

    def test_admin_can_suggest_but_weights_are_backend_only(self):
        client = self.client_for(self.admin)
        url = reverse('academy:mentor_matching')+f'?company={self.company.pk}'
        self.assertEqual(client.post(url, {'action': 'approach', 'mentor': self.mentor.pk}).status_code, 302)
        self.assertEqual(MentorApproach.objects.get().requested_by, self.owner)
        self.assertEqual(client.post(url, {'action': 'weights', 'sector': .2, 'expertise': .3, 'location': .5}).status_code, 403)
        MentorMatchingWeights.objects.create()
        self.admin.is_staff = self.admin.is_superuser = True
        self.admin.save(update_fields=['is_staff', 'is_superuser'])
        client = self.client_for(self.admin)
        backend_url = reverse('admin:academy_mentormatchingweights_change', args=[1])
        self.assertEqual(client.post(backend_url, {'sector': .2, 'expertise': .3, 'location': .5, '_save': 'Save'}).status_code, 302)
        self.assertEqual(MentorMatchingWeights.objects.get().location, .5)

    def test_company_suggestions_hide_configuration_and_scoring(self):
        client = self.client_for(self.owner)
        url = reverse('academy:mentor_matching')
        approach_mentor(self.company, self.mentor.pk, self.owner)
        response = client.get(url)
        self.assertContains(response, 'Recommended mentors')
        self.assertContains(response, f'id="mentor-details-{self.mentor.pk}"')
        self.assertContains(response, 'View details')
        self.assertNotContains(response, 'Matching weights')
        self.assertNotContains(response, 'Why this mentor?')
        self.assertNotContains(response, '% match')
        self.assertNotIn('weights_form', response.context)
        self.assertEqual(client.post(url, {'action': 'weights', 'sector': 1, 'expertise': 0, 'location': 0}).status_code, 403)

    def test_model_unavailability_is_visible_without_crash(self):
        with patch('apps.academy.matching_views.recommend_mentors', side_effect=MatchingUnavailable('Model missing')):
            response = self.client_for(self.owner).get(reverse('academy:mentor_matching'))
        self.assertContains(response, 'temporarily unavailable')
        self.assertContains(response, 'Mentor directory')

    def test_invitation_email_buttons_get_safety_and_rejection_status(self):
        with self.captureOnCommitCallbacks(execute=True):
            invitation = invite_mentor({'name': 'Invited Mentor', 'email': 'invited@example.test', 'biography': 'Full bio'}, self.admin, 'http://testserver')
        self.assertIn('Accept invitation', mail.outbox[0].alternatives[0].content)
        self.assertIn('Reject invitation', mail.outbox[0].alternatives[0].content)
        url = reverse('accounts:mentor_invitation_response', args=[invitation.token])
        self.assertEqual(self.client.get(url+'?decision=reject').status_code, 200)
        invitation.refresh_from_db(); self.assertEqual(invitation.status, 'pending')
        self.assertEqual(self.client.post(url, {'decision': 'reject'}).status_code, 200)
        invitation.refresh_from_db(); self.assertEqual(invitation.status, 'rejected')
        self.assertTrue(EmailNotification.all_companies.filter(recipient=self.admin.email, kind='mentor_matching').exists())

    def test_invitation_accept_prefills_profile_and_locks_email(self):
        invitation = invite_mentor({'name': 'Invited Mentor', 'email': 'invited@example.test', 'biography': 'Full loaded bio', 'technical_expertise': 'Cash flow', 'mentor_type': 'industry'}, self.admin, 'http://testserver')
        url = reverse('accounts:mentor_invitation_response', args=[invitation.token])
        self.assertRedirects(self.client.post(url, {'decision': 'accept'}), reverse('accounts:mentor_register'))
        response = self.client.get(reverse('accounts:mentor_register'))
        self.assertContains(response, 'Full loaded bio')
        self.assertContains(response, 'Invitation accepted.')
        response = self.client.post(reverse('accounts:mentor_register'), self.registration_data(email='attacker@example.test', expertise='Cash flow', biography='Confirmed bio'))
        self.assertEqual(response.status_code, 302)
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, 'registered')
        self.assertEqual(invitation.mentor.user.email, 'invited@example.test')

    def test_signed_in_invitee_sees_signup_choice_and_keeps_current_session(self):
        invitation = invite_mentor({'name': 'Invited Mentor', 'email': 'invited@example.test'}, self.admin, 'http://testserver')
        client = self.client_for(self.admin)
        url = reverse('accounts:mentor_invitation_response', args=[invitation.token])
        response = client.post(url, {'decision': 'accept'}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Sign out and continue to mentor signup')
        self.assertContains(response, 'private browser window')
        self.assertEqual(int(client.session['_auth_user_id']), self.admin.pk)
        self.assertFalse(User.all_companies.filter(email='invited@example.test').exists())
        response = client.post(url, {'decision': 'continue_signup'}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Apply as a mentor')
        self.assertContains(response, 'Invitation accepted.')
        self.assertNotIn('_auth_user_id', client.session)
        self.assertEqual(client.session['mentor_invitation_token'], str(invitation.token))
        self.assertEqual(EmailNotification.all_companies.filter(event_key__startswith=f'mentor-invitation-response:{invitation.pk}:').count(), 1)

    def test_expired_invitation_cannot_sign_out_existing_user(self):
        invitation = invite_mentor({'name': 'Expired Mentor', 'email': 'expired@example.test'}, self.admin, 'http://testserver')
        invitation.status = 'accepted'
        invitation.expires_at = timezone.now() - timedelta(seconds=1)
        invitation.save(update_fields=['status', 'expires_at'])
        client = self.client_for(self.admin)
        response = client.post(reverse('accounts:mentor_invitation_response', args=[invitation.token]), {'decision': 'continue_signup'})
        self.assertContains(response, 'expired')
        self.assertEqual(int(client.session['_auth_user_id']), self.admin.pk)
        self.assertNotIn('mentor_invitation_token', client.session)

    def test_expired_invitation_cannot_be_accepted(self):
        invitation = invite_mentor({'name': 'Expired Mentor', 'email': 'expired@example.test'}, self.admin, 'http://testserver')
        invitation.expires_at = timezone.now()-timedelta(seconds=1)
        invitation.save(update_fields=['expires_at'])
        url = reverse('accounts:mentor_invitation_response', args=[invitation.token])
        self.assertContains(self.client.post(url, {'decision': 'accept'}), 'expired')
        invitation.refresh_from_db(); self.assertEqual(invitation.status, 'pending')

    def test_signed_approach_email_response_and_tampering(self):
        approach = approach_mentor(self.company, self.mentor.pk, self.owner)
        token = signing.dumps({'approach': approach.pk, 'mentor': self.mentor_user.pk}, salt='mentor-approach')
        url = reverse('accounts:mentor_approach_response', args=[token])
        self.client.get(url+'?decision=accept')
        approach.refresh_from_db(); self.assertEqual(approach.status, 'pending')
        self.assertEqual(self.client.post(url, {'decision': 'accept'}).status_code, 200)
        approach.refresh_from_db(); self.assertEqual(approach.status, 'approved')
        tampered = reverse('accounts:mentor_approach_response', args=[token+'tampered'])
        self.assertEqual(self.client.get(tampered).status_code, 400)

    def test_csv_import_validates_all_rows_before_inviting(self):
        client = self.client_for(self.admin)
        upload = SimpleUploadedFile('mentors.csv', b'name,email,latitude,longitude\nGood,good@example.test,0,0\nBad,bad@example.test,91,0\n', content_type='text/csv')
        response = client.post(reverse('academy:mentor_matching'), {'action': 'import', 'mentors_csv': upload})
        self.assertContains(response, 'CSV row 3')
        self.assertEqual(MentorInvitation.objects.count(), 0)
        upload = SimpleUploadedFile('mentors.csv', b'name,email,biography\nGood,good@example.test,Loaded biography\n', content_type='text/csv')
        self.assertEqual(client.post(reverse('academy:mentor_matching'), {'action': 'import', 'mentors_csv': upload}).status_code, 302)
        self.assertEqual(MentorInvitation.objects.get().profile_data['biography'], 'Loaded biography')

    def test_csrf_required_for_email_decisions(self):
        invitation = invite_mentor({'name': 'CSRF Mentor', 'email': 'csrf@example.test'}, self.admin, 'http://testserver')
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post(reverse('accounts:mentor_invitation_response', args=[invitation.token]), {'decision': 'accept'}).status_code, 403)
