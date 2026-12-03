import json
import uuid
from unittest.mock import patch
from django.test import TestCase, SimpleTestCase
from apps.accounts.models import User
from apps.accounts.test_helpers import verified_user
from apps.companies.models import Company
from apps.ai.models import AIConfiguration, Agent, AgentRun, MaturityProfile, KnowledgeSource, BusinessDataRevision
from functionalities.ai.intelligence.maturity import assess, INDICATORS, FACTORS
from functionalities.ai.maturity_advisor import ensure_advisor
from functionalities.ai.jobs import process_one

API='/api/v1/ai/studio/'


class AuthorModelTests(SimpleTestCase):
    def test_financial_values_and_legacy_scores_cannot_manufacture_a_stage(self):
        result=assess([{'revenue':'100000000','customers':999,'net_profit':'9000000'}],{key:4 for key in INDICATORS})
        self.assertEqual(result['stage'],'Insufficient evidence')
        self.assertIsNone(result['stage_number'])
        self.assertNotIn('coverage',result)
        self.assertNotIn('gates',result)

    def test_owner_stage_is_retained_as_hypothesis_and_success_has_both_paths(self):
        result=assess(profile={'proposed_stage':'resource_maturity','management_style':'Owner decides everything.'})
        self.assertEqual(result['proposed_stage_label'],'Resource maturity')
        self.assertIsNone(result['stage_number'])
        self.assertIn('hypothesis',result['limitations'])
        self.assertEqual(len(result['stages']),6)


class MaturityAdvisorTests(TestCase):
    def setUp(self):
        self.company=Company.objects.create(name='Author model test',slug='author-model-test')
        self.other=Company.objects.create(name='Other author model test',slug='other-author-model-test')
        self.owner=verified_user(User.objects,company=self.company,username='owner',role='admin')
        self.other_owner=verified_user(User.objects,company=self.other,username='owner',role='admin')
        AIConfiguration.objects.create(company=self.company,provider='local')
        self.client.force_login(self.owner)

    def post(self,path,payload):
        return self.client.post(API+path,json.dumps(payload),content_type='application/json')

    def save_profile(self,payload):
        return self.client.patch(API+'maturity-profile/',json.dumps(payload),content_type='application/json')

    def test_setup_ingests_cited_note_once_without_full_text_or_other_models(self):
        first=self.post('maturity-setup/',{})
        second=self.post('maturity-setup/',{})
        self.assertEqual(first.status_code,200,first.content)
        self.assertEqual(first.json()['id'],second.json()['id'])
        source=KnowledgeSource.objects.get(company=self.company)
        self.assertEqual(source.kind,'teaching_note')
        self.assertEqual(source.chunks.count(),1)
        self.assertEqual(source.status,'verified')
        self.assertIn('hbr.org/1983/05',source.source_url)
        self.assertNotIn('McKenzie',source.cleaned_text)
        self.assertEqual(self.client.get('/ai/studio/maturity/').status_code,200)
        self.assertContains(self.client.get('/ai/studio/maturity/'),'Equations and source boundaries')

    def test_saved_facts_are_company_scoped_and_audited(self):
        payload={key:'Actual narrative for '+key for key in FACTORS}
        payload['proposed_stage']='survival'
        saved=self.save_profile(payload)
        self.assertEqual(saved.status_code,200,saved.content)
        result=self.client.get(API+'maturity-assessment/').json()['assessment']
        self.assertEqual(result['missing_details'],[])
        self.assertEqual(result['proposed_stage_label'],'Survival')
        self.assertIsNone(result['stage_number'])
        self.assertTrue(BusinessDataRevision.objects.filter(company=self.company,record_type='maturityprofile').exists())
        self.client.force_login(self.other_owner)
        self.assertEqual(self.client.get(API+'maturity-profile/').json()['management_style'],'')
        self.assertEqual(self.client.get(API+'maturity-assessment/').json()['assessment']['stage'],'Insufficient evidence')

    def test_foreign_or_unverified_supporting_source_is_rejected(self):
        source=ensure_advisor(self.other_owner).sources.first()
        source.kind='procedure';source.save(update_fields=['kind'])
        response=self.save_profile({'source_id':source.pk})
        self.assertEqual(response.status_code,400)
        self.assertEqual(self.save_profile({'proposed_stage':'super_mature'}).status_code,400)

    def test_non_admin_cannot_write_profile_and_revoked_evidence_is_not_reviewed(self):
        manager=verified_user(User.objects,company=self.company,username='manager',role='director')
        self.client.force_login(manager)
        self.assertEqual(self.save_profile({'management_style':'Unapproved change'}).status_code,403)
        self.client.force_login(self.owner)
        source=ensure_advisor(self.owner).sources.first();source.kind='procedure';source.save(update_fields=['kind'])
        self.assertEqual(self.save_profile({'source_id':source.pk}).status_code,200)
        source.status='rejected';source.save(update_fields=['status'])
        assessment=self.client.get(API+'maturity-assessment/').json()['assessment']
        self.assertFalse(assessment['company_evidence']['reviewed'])
        self.assertIsNone(assessment['company_evidence']['source_id'])

    @patch('functionalities.ai.ollama.call',return_value={'done_reason':'stop','message':{'content':'The owner-led management described may fit an early stage. Compare it with the authors’ descriptions; this is a tentative interpretation.'}})
    def test_background_workflow_uses_order_current_facts_and_previous_draft_context(self,call):
        config=AIConfiguration.objects.get(company=self.company);config.provider='ollama';config.model='tinyllama:latest';config.save()
        maturity=ensure_advisor(self.owner)
        operations=Agent.objects.create(company=self.company,name='Operations first',function='operations',tools=['operations'],objective='Review recorded business activity.')
        self.save_profile({'management_style':'CURRENT FACT: the owner directly supervises staff.'})
        workflow=self.post('workflows/',{'name':'Author-model sequence','agent_ids':[operations.pk,maturity.pk]})
        self.assertEqual(workflow.status_code,201,workflow.content)
        response=self.post('runs/',{'workflow_id':workflow.json()['id'],'question':'Review business maturity and company operations','background':True,'request_key':str(uuid.uuid4())})
        self.assertEqual(response.status_code,202,response.content)
        process_one()
        run=AgentRun.objects.get(company=self.company)
        self.assertEqual(run.status,'completed',run.error)
        self.assertEqual([step['agent_id'] for step in run.result['steps']],[operations.pk,maturity.pk])
        payload=str(call.call_args.args[1]['messages'])
        self.assertIn('CURRENT FACT',payload)
        self.assertIn('Earlier workflow draft context',payload)
        self.assertIn('hypothesis',payload)
        self.assertEqual(run.result['steps'][1]['completion']['provider'],'ollama_tinyllama_rag')

    @patch('functionalities.ai.ollama.call',return_value={'message':{'content':'Your maturity score is 80% and the threshold is 60.'}})
    def test_ai_invented_threshold_is_not_presented_as_author_model(self,call):
        from functionalities.ai.studio import execute
        config=AIConfiguration.objects.get(company=self.company);config.provider='ollama';config.model='tinyllama:latest';config.save()
        run=execute(self.owner,agent=ensure_advisor(self.owner),question='Assess business maturity',request_key=uuid.uuid4())
        self.assertEqual(run.result['steps'][0]['completion']['response_mode'],'evidence_only')
        self.assertNotIn('80%',run.result['steps'][0]['completion']['answer'])
