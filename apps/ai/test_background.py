import uuid
from unittest.mock import patch
from django.test import TestCase
from django.utils import timezone
from apps.companies.models import Company
from apps.accounts.models import User
from apps.accounts.test_helpers import verified_user
from apps.ai.models import Agent, AIConfiguration, AIJob
from functionalities.ai.jobs import enqueue, process_one


class BackgroundTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(name='Queue company', slug='queue-company')
        self.user = verified_user(User.objects, company=self.company, username='owner', role='admin')
        self.agent = Agent.objects.create(company=self.company, name='Queue advisor', objective='Review evidence', tools=['knowledge'])
        AIConfiguration.objects.create(company=self.company, provider='local')

    def test_run_completes_and_job_payload_is_cleared(self):
        job = enqueue(self.user, 'run', {'agent_id': self.agent.pk, 'question': 'Review evidence', 'request_key': str(uuid.uuid4())})
        self.assertTrue(process_one())
        job.refresh_from_db()
        self.assertEqual(job.status, 'completed', job.error)
        self.assertIn('run_id', job.result)
        self.assertEqual(job.payload, {})

    def test_duplicate_queue_requests_are_idempotent(self):
        payload = {'agent_id': self.agent.pk, 'question': 'Review evidence', 'request_key': str(uuid.uuid4())}
        first = enqueue(self.user, 'run', payload)
        second = enqueue(self.user, 'run', payload)
        self.assertEqual(first.pk, second.pk)
        with self.assertRaises(ValueError):
            enqueue(self.user, 'run', {**payload, 'question': 'Different question'})

    @patch('functionalities.ai.ollama.embed', return_value=[[0.25, 0.75]])
    def test_ingestion_indexes_domain_and_embedding_without_auto_verification(self, embed):
        import base64
        from apps.ai.models import KnowledgeDomain, KnowledgeSource
        domain = KnowledgeDomain.objects.create(company=self.company, name='Finance')
        AIConfiguration.objects.filter(company=self.company).update(embedding_model='embeddinggemma')
        job = enqueue(self.user, 'ingest', {'name': 'finance.txt', 'data': base64.b64encode(b'Invoice collection requires reconciling customer payments with ledger records.').decode(),
            'metadata': {'title': 'Finance guide', 'kind': 'procedure', 'license': 'Original test', 'rights_confirmed': True, 'domain_id': domain.pk}})
        process_one()
        job.refresh_from_db()
        self.assertEqual(job.status, 'completed', job.error)
        source = KnowledgeSource.objects.get(pk=job.result['source_id'])
        self.assertEqual(source.domain_id, domain.pk)
        self.assertEqual(source.status, 'pending')
        self.assertEqual(source.chunks.first().embedding, [0.25, 0.75])

    def test_async_api_and_private_job_status(self):
        import json
        self.client.force_login(self.user)
        response = self.client.post('/api/v1/ai/studio/runs/', json.dumps({'background': True, 'agent_id': self.agent.pk, 'question': 'Review evidence', 'request_key': str(uuid.uuid4())}), content_type='application/json')
        self.assertEqual(response.status_code, 202, response.content)
        process_one()
        response = self.client.get('/api/v1/ai/studio/jobs/' + str(response.json()['job_id']) + '/')
        self.assertEqual(response.json()['status'], 'completed')
        other = verified_user(User.objects, company=self.company, username='another-owner', role='admin')
        self.client.force_login(other)
        self.assertEqual(self.client.get('/api/v1/ai/studio/jobs/' + str(response.json()['id']) + '/').status_code, 404)

    def test_failure_retries_then_becomes_visible_failure(self):
        job = enqueue(self.user, 'unknown', {})
        for attempt in range(3):
            AIJob.all_companies.filter(pk=job.pk).update(available_at=timezone.now())
            process_one()
        job.refresh_from_db()
        self.assertEqual(job.status, 'failed')
        self.assertEqual(job.attempts, 3)
        self.assertTrue(job.error)

    def test_revoked_user_cannot_execute_queued_work(self):
        job = enqueue(self.user, 'run', {'agent_id': self.agent.pk, 'question': 'Review evidence', 'request_key': str(uuid.uuid4())})
        self.user.invitation_pending = True
        self.user.save()
        process_one()
        job.refresh_from_db()
        self.assertNotEqual(job.status, 'completed')

    @patch('functionalities.ai.ollama.call')
    def test_ollama_response_is_validated(self, call):
        from functionalities.ai.ollama import complete
        call.return_value = {'message': {'content': '{"answer":"Review evidence","recommendations":[],"citations":["C1"]}'}}
        config = AIConfiguration(company=self.company, provider='ollama', model='ministral-3:3b')
        result = complete(config, {'allowed_ids': ['C1']})
        self.assertEqual(result['provider'], 'ollama')
        self.assertEqual(call.call_args.args[1]['model'], 'ministral-3:3b')
