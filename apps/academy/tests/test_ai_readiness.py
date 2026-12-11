from datetime import timedelta
from unittest.mock import patch
from django.test import TestCase
from django.utils import timezone
from apps.accounts.models import User
from apps.accounts.test_helpers import verified_user
from apps.companies.models import Company
from apps.ai.models import AIJob, PageBot
from functionalities.ai.jobs import process_one


class AIReadinessTests(TestCase):
    url = '/academy/administration/ai-readiness/'

    def setUp(self):
        self.company = Company.objects.create(name='AI status', slug='ai-status')
        self.admin = verified_user(User.objects, company=self.company, username='status-admin', is_superuser=True, role='admin')
        self.staff = verified_user(User.objects, company=self.company, username='status-staff')
        self.client.force_login(self.admin)

    def test_only_platform_admin_may_check_and_get_does_not_enqueue(self):
        self.assertEqual(self.client.get(self.url).json()['state'], 'unchecked')
        self.assertFalse(AIJob.all_companies.exists())
        self.client.force_login(self.staff)
        for method in (self.client.get, self.client.post):
            self.assertEqual(method(self.url).status_code, 403)
        self.assertFalse(AIJob.all_companies.exists())

    @patch('functionalities.ai.ollama.call', return_value={'message': {'content':'Ready to help.'}})
    def test_green_requires_real_response_through_worker_and_expires(self, call):
        for _ in range(2):
            response = self.client.post(self.url)
            self.assertEqual(response.json()['state'], 'checking')
            self.assertFalse(response.json()['ready'])
        self.assertEqual(AIJob.all_companies.count(), 1)
        self.assertTrue(process_one())
        result = self.client.get(self.url).json()
        self.assertTrue(result['ready'])
        self.assertEqual(call.call_args.args[0], '/api/chat')
        self.assertNotIn('AI status', str(call.call_args))  # Synthetic prompt, no company data.
        AIJob.all_companies.update(updated_at=timezone.now()-timedelta(minutes=6))
        self.assertEqual(self.client.get(self.url).json()['state'], 'stale')

    @patch('functionalities.ai.ollama.call', side_effect=ValueError('Ollama service cannot be reached.'))
    def test_failure_shows_reason_and_never_green(self, call):
        self.client.post(self.url)
        process_one()
        result = self.client.get(self.url).json()
        self.assertFalse(result['ready'])
        self.assertIn('cannot be reached', result['message'])

    @patch('functionalities.ai.ollama.call', return_value={'message': {'content':''}})
    def test_empty_answer_is_not_ready(self, call):
        self.client.post(self.url)
        process_one()
        self.assertFalse(self.client.get(self.url).json()['ready'])

    def test_stopped_worker_is_not_ready(self):
        self.client.post(self.url)
        AIJob.all_companies.update(created_at=timezone.now()-timedelta(minutes=4))
        result = self.client.get(self.url).json()
        self.assertEqual(result['state'], 'unavailable')
        self.assertIn('worker', result['message'])

    def test_other_company_success_is_not_visible(self):
        other = Company.objects.create(name='Other', slug='status-other')
        user = verified_user(User.objects, company=other, username='other-admin', is_superuser=True)
        AIJob.all_companies.create(company=other, requested_by=user, kind='readiness', payload={},
            status='completed', result={'ready':True, 'model':'tinyllama:latest'})
        self.assertEqual(self.client.get(self.url).json()['state'], 'unchecked')

    def test_model_change_invalidates_previous_success(self):
        AIJob.all_companies.create(company=self.company, requested_by=self.admin, kind='readiness', payload={},
            status='completed', result={'ready':True, 'model':'old-model'})
        self.assertFalse(self.client.get(self.url).json()['ready'])
