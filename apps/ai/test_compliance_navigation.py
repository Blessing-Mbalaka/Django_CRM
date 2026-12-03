import json
import uuid
from unittest.mock import patch
from django.test import TestCase
from apps.companies.models import Company
from apps.accounts.models import User
from apps.accounts.test_helpers import verified_user
from apps.ai.models import Agent, AIConfiguration, AIJob, BusinessProfile
from functionalities.ai.compliance import seed_rules, compliance_snapshot


class ComplianceNavigationTests(TestCase):
    def setUp(self):
        seed_rules()
        self.company = Company.objects.create(name='Compliance navigation', slug='compliance-navigation')
        self.user = verified_user(User.objects, company=self.company, username='owner', role='admin')
        self.agent = Agent.objects.create(company=self.company, name='Compliance Advisor', function='compliance', objective='Check compliance facts.', tools=['compliance', 'knowledge'])
        AIConfiguration.objects.create(company=self.company, provider='ollama', model='ministral-3:3b')
        self.client.force_login(self.user)

    def test_bot_sections_are_sidebar_navigation_with_real_routes(self):
        for section in ['advisor', 'agents', 'page-bots', 'business', 'maturity', 'knowledge', 'configuration', 'workflows', 'background-tasks', 'history']:
            path = '/ai/studio/' if section == 'advisor' else '/ai/studio/' + section + '/'
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.context['bot_section'], section)
            self.assertEqual(len(response.context['bot_navigation'][0]['items']), 10)
            self.assertContains(response, 'data-bot-section="business"')
            self.assertNotContains(response, '<nav class="studio-tabs"')
        self.assertEqual(self.client.get('/ai/studio/not-a-section/').status_code, 404)

    @patch('functionalities.ai.ollama.complete', side_effect=AssertionError('No model should be called'))
    def test_missing_profile_returns_direct_prompt_even_with_ai_requested(self, complete):
        response = self.client.post('/api/v1/ai/studio/runs/', json.dumps({'agent_id': self.agent.pk, 'question': 'Review our compliance obligations',
            'request_key': str(uuid.uuid4()), 'background': True, 'ai_explanation': True}), content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(AIJob.objects.filter(company=self.company).count(), 0)
        result = response.json()['result']['steps'][0]['completion']
        self.assertEqual(result['provider'], 'compliance_rules')
        self.assertIn('Please go to Company & Compliance', result['answer'])
        self.assertTrue(result['missing_details'])
        self.assertEqual(result['details_url'], '/ai/studio/business/')
        self.assertIn('No website or textbook upload is required', result['answer'])
        complete.assert_not_called()

    def test_false_and_zero_are_not_reported_as_missing(self):
        BusinessProfile.objects.create(company=self.company, entity_type='sole_trader', employee_count=0, vat_registered=False, processes_personal_data=False)
        missing = compliance_snapshot(self.user, self.company.pk)['missing_details']
        self.assertNotIn('employee count', missing)
        self.assertNotIn('VAT registration status', missing)
        self.assertNotIn('whether the company processes personal information', missing)

    def test_context_explains_empty_library_and_missing_company_details(self):
        context = self.client.get('/api/v1/ai/studio/context/').json()
        self.assertEqual(context['knowledge'], {'total': 0, 'verified': 0})
        self.assertTrue(context['compliance']['missing_details'])

    def test_finances_question_suggests_finance_agent_without_reading_its_tools(self):
        finance=Agent.objects.create(company=self.company,name='Finance Advisor',function='finance',objective='Review financial records',tools=['financial'])
        response=self.client.post('/api/v1/ai/studio/runs/',json.dumps({'agent_id':self.agent.pk,'question':'Please help me with my finances','request_key':str(uuid.uuid4())}),content_type='application/json')
        self.assertEqual(response.status_code,200,response.content)
        step=response.json()['result']['steps'][0]
        self.assertEqual(step['completion']['suggested_agent_id'],finance.pk)
        self.assertEqual(step['tools'],{})
        self.assertTrue(step['query_plan']['in_scope'])

    @patch('functionalities.ai.ollama.call', return_value={'message': {'content': 'Review the filing obligations listed in your screening.'}})
    def test_saved_tinyllama_explains_compliance_without_uploads_or_checkbox(self, call):
        from datetime import date
        from apps.ai.models import TurnoverDeclaration, AgentRun
        from functionalities.ai.jobs import process_one
        AIConfiguration.objects.filter(company=self.company).update(model='tinyllama:latest')
        BusinessProfile.objects.create(company=self.company, entity_type='private_company', incorporation_date=date(2020,1,1),
            financial_year_end=date(2025,12,31), employee_count=0, processes_personal_data=False, vat_registered=False)
        TurnoverDeclaration.objects.create(company=self.company, period_start=date(2025,1,1), period_end=date(2025,12,31),
            annual_turnover=100, taxable_supplies_12m=100, expected_taxable_supplies_12m=100, declared_by=self.user)
        response = self.client.post('/api/v1/ai/studio/runs/', json.dumps({'agent_id':self.agent.pk,
            'question':'Please advise on my compliance','request_key':str(uuid.uuid4()),'background':True,'ai_explanation':False}), content_type='application/json')
        self.assertEqual(response.status_code,202,response.content)
        process_one()
        job=AIJob.objects.get(pk=response.json()['job_id'])
        self.assertEqual(job.status,'completed',job.error)
        run=AgentRun.objects.get(pk=job.result['run_id'])
        self.assertEqual(run.result['provider'],'ollama_tinyllama_rag')
        self.assertEqual(run.result['model'],'tinyllama:latest')
        self.assertTrue(run.request_options['ai_explanation'])
        self.assertIn('compliance',run.result['steps'][0]['tools'])
        call.assert_called_once()
