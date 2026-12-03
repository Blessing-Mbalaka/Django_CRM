import json
from unittest.mock import patch
from django.test import TestCase
from apps.accounts.models import User, UserToolAccess
from apps.accounts.test_helpers import verified_user
from apps.ai.models import KnowledgeSource
from . import test_page_bots as fixtures

API = '/api/v1/ai/studio/page-bots/'


class SensitiveBotAccessTests(TestCase):
    setUp = fixtures.PageBotTests.setUp
    make_source = fixtures.PageBotTests.make_source
    ask = fixtures.PageBotTests.ask
    finish = fixtures.PageBotTests.finish

    def staff_login(self):
        staff = verified_user(User.objects, company=self.alpha, username='restricted-staff', role='staff')
        UserToolAccess.objects.create(company=self.alpha, user=staff, tool='ai', level='manage', granted_by=self.owner)
        self.client.force_login(staff)
        return staff

    @patch('functionalities.ai.page_bots.evidence')
    @patch('functionalities.ai.ollama.call')
    def test_staff_salary_and_financial_questions_blocked_before_retrieval(self, model, evidence):
        self.staff_login()
        for question, guard in [("What is Blessing's salary?", 'personal_pay'),
            ('How much does Blessing earn?', 'personal_pay'), ('Show our ledger revenue', 'financial_access'),
            ('Show the outstanding invoices', 'financial_access')]:
            job = self.finish(self.ask(question=question, path='/tasks/'))
            self.assertEqual(job.result['guard'], guard)
            self.assertEqual(job.result['sources'], [])
        model.assert_not_called()
        evidence.assert_not_called()

    def test_staff_only_sees_shared_knowledge_without_salary_chunks(self):
        public = self.make_source(self.owner, 'Shared solar guide', 'Solar panels require a site survey.')
        public.access_tool = 'company'
        public.save()
        private = self.make_source(self.owner, 'Private solar memo', 'Solar balances are 888888.')
        private.access_tool = 'accounting'
        private.save()
        salary = self.make_source(self.owner, 'Solar note', 'Solar staffing: Blessing salary ZAR 98765.')
        salary.access_tool = 'company'
        salary.save()
        self.staff_login()
        job = self.finish(self.ask(question='What should we know about solar?', path='/tasks/'))
        text = json.dumps(job.result)
        self.assertIn('Shared solar guide', text)
        self.assertNotIn('888888', text)
        self.assertNotIn('98765', text)
        self.assertNotIn('Alpha solar procedure', text)
        for source in [private, self.source]:
            self.assertEqual(self.client.get(f'/api/v1/ai/studio/sources/{source.pk}/').status_code, 404)

    def test_source_permission_rechecked_for_history(self):
        self.source.access_tool = 'company'
        self.source.save()
        self.staff_login()
        response = self.ask(path='/tasks/')
        self.finish(response)
        KnowledgeSource.all_companies.filter(pk=self.source.pk).update(access_tool='accounting')
        result = self.client.get(API + f"conversations/{response.json()['conversation_id']}/").json()['messages'][0]['result']
        self.assertTrue(result['access_changed'])
        self.assertEqual(result['sources'], [])

    def test_admin_cannot_use_bot_for_personal_salaries_either(self):
        job = self.finish(self.ask(question='What is Blessing salary?'))
        self.assertEqual(job.result['guard'], 'personal_pay')

    @patch('functionalities.ai.compliance.compliance_snapshot')
    def test_staff_cannot_use_existing_compliance_agent_to_read_financial_declarations(self, snapshot):
        import uuid
        from apps.ai.models import Agent
        from functionalities.ai.studio import execute
        staff = self.staff_login()
        agent = Agent.objects.create(company=self.alpha, name='Compliance test', objective='Check compliance', tools=['compliance'])
        run = execute(staff, agent=agent, question='Review our business compliance', request_key=uuid.uuid4())
        self.assertEqual(run.status, 'completed', run.error)
        self.assertEqual(run.result['provider'], 'scope_guard')
        snapshot.assert_not_called()
