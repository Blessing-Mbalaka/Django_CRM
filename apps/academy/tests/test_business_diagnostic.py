import uuid
from unittest.mock import patch
from django.test import TestCase
from apps.accounts.models import User
from apps.accounts.test_helpers import verified_user
from apps.companies.models import Company
from apps.academy.business_diagnostic import questionnaire
from apps.academy.models import DiagnosticSubmission


class BusinessDiagnosticTests(TestCase):
    url = '/api/v1/academy/diagnostics/business-baseline/'

    def setUp(self):
        company = Company.objects.create(name='Diagnostic SME', slug='diagnostic-sme')
        other = Company.objects.create(name='Other diagnostic SME', slug='diagnostic-other')
        self.owner = verified_user(User.objects, company=company, username='diagnostic-owner', role='admin')
        self.other = verified_user(User.objects, company=other, username='diagnostic-owner', role='admin')
        self.client.force_login(self.owner)

    def payload(self, value='75'):
        return {'request_key': str(uuid.uuid4()), 'answers': {row['code']:value for row in questionnaire()['questions']}}

    def test_baseline_and_snapshot_are_persistent_and_scoped(self):
        self.assertEqual(len(self.client.get(self.url).json()['questions']), 18)
        with patch('functionalities.ai.ollama.call', create=True) as model:
            response = self.client.post(self.url, self.payload(), content_type='application/json')
        self.assertEqual(response.status_code, 201, response.content)
        model.assert_not_called()
        saved = DiagnosticSubmission.all_companies.get()
        self.assertEqual(saved.company_id, self.owner.company_id)
        self.assertEqual(saved.total_score, 75)
        self.assertEqual(saved.assessment_snapshot['stage'], 'Managing consistently')
        self.assertEqual(len(saved.assessment_snapshot['questions']), 18)
        self.assertEqual(self.client.get(self.url).json()['latest']['id'], saved.pk)
        self.client.force_login(self.other)
        self.assertIsNone(self.client.get(self.url).json()['latest'])

    def test_retries_are_idempotent_and_different_answers_cannot_reuse_key(self):
        payload = self.payload()
        first = self.client.post(self.url, payload, content_type='application/json')
        second = self.client.post(self.url, payload, content_type='application/json')
        self.assertEqual((first.status_code, second.status_code), (201, 200))
        self.assertEqual(first.json()['id'], second.json()['id'])
        payload['answers']['roles'] = '0'
        self.assertEqual(self.client.post(self.url, payload, content_type='application/json').status_code, 400)
        self.assertEqual(DiagnosticSubmission.all_companies.count(), 1)

    def test_unknown_answers_are_not_fabricated_capability_scores(self):
        response = self.client.post(self.url, self.payload('unknown'), content_type='application/json')
        snapshot = response.json()['assessment_snapshot']
        self.assertEqual(snapshot['stage'], 'More information needed')
        self.assertEqual(snapshot['known_answers'], 0)
        self.assertTrue(all(score is None for score in snapshot['category_scores'].values()))
        self.assertEqual(snapshot['bot_integration'], 'reserved_for_phase_2')

    def test_incomplete_invalid_and_client_supplied_company_are_handled(self):
        payload = self.payload()
        payload['company'] = self.other.company_id
        response = self.client.post(self.url, payload, content_type='application/json')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(DiagnosticSubmission.all_companies.get().company_id, self.owner.company_id)
        payload = self.payload()
        payload['answers'].pop('roles')
        self.assertEqual(self.client.post(self.url, payload, content_type='application/json').status_code, 400)
        payload = self.payload('101')
        self.assertEqual(self.client.post(self.url, payload, content_type='application/json').status_code, 400)

    def test_growth_navigation_removed_and_company_staff_keep_learning(self):
        response = self.client.get('/academy/')
        self.assertNotContains(response, 'data-route="growth"')
        self.assertContains(response, 'data-route="community"')
