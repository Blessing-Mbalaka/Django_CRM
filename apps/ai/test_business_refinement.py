import json
from unittest.mock import patch
from django.test import TestCase
from apps.accounts.models import User
from apps.accounts.test_helpers import verified_user
from apps.companies.models import Company
from apps.ai.models import AIConfiguration, AIJob, BusinessProfile
from functionalities.ai.jobs import process_one
from functionalities.ai.business_refinement import refine


class BusinessRefinementTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(name='Refinement company', slug='refinement-company')
        self.owner = verified_user(User.objects, company=self.company, username='owner', role='admin')
        self.manager = verified_user(User.objects, company=self.company, username='manager', role='director')
        self.config = AIConfiguration.objects.create(company=self.company, provider='ollama', model='ministral-3:3b')
        self.profile = BusinessProfile.objects.create(company=self.company, business_description='We sell shoes and deliver orders.')
        self.client.force_login(self.owner)

    def request(self, text):
        return self.client.post('/api/v1/ai/studio/business-profile/refine/', json.dumps({'description': text}), content_type='application/json')

    @patch('functionalities.ai.ollama.call')
    def test_refinement_is_queued_and_never_autosaves(self, call):
        call.return_value = {'message': {'content': json.dumps({'answer': 'The business sells footwear and fulfils customer delivery orders. Relevant process areas include sales and order management and service delivery.', 'recommendations': [], 'citations': ['P03', 'P05']})}}
        response = self.request('we sell shoes and deliver')
        self.assertEqual(response.status_code, 202, response.content)
        self.assertFalse(response.json()['saved'])
        self.assertTrue(process_one())
        job = AIJob.objects.get(pk=response.json()['job_id'])
        self.assertEqual(job.status, 'completed', job.error)
        self.assertIn('sells footwear', job.result['refined_text'])
        self.assertEqual(job.result['process_areas'], ['Sales and order management', 'Operations and service delivery'])
        self.assertFalse(job.result['saved'])
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.business_description, 'We sell shoes and deliver orders.')
        payload = call.call_args.args[1]
        self.assertIn('business-process editor', payload['messages'][0]['content'])
        self.assertIn('Do not invent revenue', payload['messages'][0]['content'])

    def test_owner_can_edit_and_explicitly_save_the_draft(self):
        response = self.client.patch('/api/v1/ai/studio/business-profile/', json.dumps({'business_description': 'Owner-edited sales and fulfilment description.'}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.business_description, 'Owner-edited sales and fulfilment description.')

    def test_empty_and_oversized_inputs_are_rejected(self):
        self.assertEqual(self.request('').status_code, 400)
        self.assertEqual(self.request('x' * 6001).status_code, 400)
        self.assertEqual(AIJob.objects.count(), 0)

    def test_company_manager_cannot_refine_owner_profile(self):
        self.client.force_login(self.manager)
        self.assertEqual(self.request('We sell goods.').status_code, 403)

    def test_local_report_mode_and_unapproved_cloud_are_explicit_errors(self):
        self.config.provider = 'local'
        self.config.save()
        self.assertEqual(self.request('We sell goods.').status_code, 400)
        self.config.provider = 'gemini'
        self.config.allow_cloud_data = False
        self.config.save()
        self.assertEqual(self.request('We sell goods.').status_code, 400)
        self.assertEqual(AIJob.objects.count(), 0)

    @patch('functionalities.ai.ollama.call', side_effect=ValueError('Ollama unavailable'))
    def test_provider_failure_preserves_existing_description(self, call):
        response = self.request('We sell goods.')
        process_one()
        job = AIJob.objects.get(pk=response.json()['job_id'])
        self.assertEqual(job.status, 'retrying')
        self.assertIn('Ollama unavailable', job.error)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.business_description, 'We sell shoes and deliver orders.')

    @patch('functionalities.ai.ollama.call')
    def test_unknown_process_code_is_rejected(self, call):
        call.return_value = {'message': {'content': json.dumps({'answer': 'Invented process', 'recommendations': [], 'citations': ['FAKE-ISO-CERTIFIED']})}}
        with self.assertRaises(ValueError):
            refine(self.owner, 'We sell goods.')

    @patch('functionalities.ai.ollama.requests.Session')
    def test_memory_error_survives_retries_and_is_visible_to_owner(self, session):
        from django.utils import timezone
        session.return_value.post.return_value.status_code = 500
        session.return_value.post.return_value.json.return_value = {'error': 'model requires more system memory than is available'}
        response = self.request('We sell goods.')
        job_id = response.json()['job_id']
        for attempt in range(3):
            AIJob.all_companies.filter(pk=job_id).update(available_at=timezone.now())
            process_one()
            job = AIJob.objects.get(pk=job_id)
            self.assertEqual(job.status, 'failed' if attempt == 2 else 'retrying')
            self.assertIn('not enough available system memory', job.error)
        visible = self.client.get(f'/api/v1/ai/studio/jobs/{job_id}/')
        self.assertEqual(visible.status_code, 200)
        self.assertIn('try again later', visible.json()['error'])
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.business_description, 'We sell shoes and deliver orders.')
