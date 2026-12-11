"""Page bot acceptance: tenant isolation, durable queue, retrieval and follow-ups."""
import json
import uuid
from datetime import timedelta
from unittest.mock import patch
from django.test import TestCase
from django.utils import timezone
from apps.accounts.models import User, UserToolAccess
from apps.accounts.test_helpers import verified_user
from apps.companies.models import Company
from apps.ai.models import PageBot, BotConversation, BotMessage, AIJob, Agent, AgentSource, BusinessProfile
from apps.academy.models import FundingOpportunity
from functionalities.ai.jobs import process_one
from functionalities.ai.knowledge import ingest_source
from functionalities.ai.page_bots import submit, evidence, configuration, page_context

API = '/api/v1/ai/studio/page-bots/'


class PageBotTests(TestCase):
    def setUp(self):
        self.alpha = Company.objects.create(name='Alpha', slug='page-alpha', industry='solar', interests='renewable energy')
        self.beta = Company.objects.create(name='Beta', slug='page-beta')
        self.owner = verified_user(User.objects, company=self.alpha, username='page-owner', role='admin')
        self.other = verified_user(User.objects, company=self.beta, username='page-other', role='admin')
        self.colleague = verified_user(User.objects, company=self.alpha, username='page-colleague', role='director')
        self.bot = PageBot.objects.create(company=self.alpha, page='general', capabilities=['profile', 'knowledge'], generate_explanation=False)
        self.source = self.make_source(self.owner, 'Alpha solar procedure', 'Solar installation requires a site survey and trained installers. Review energy demand before choosing panels.')
        self.make_source(self.other, 'BETA SECRET', 'Solar installation BETA SECRET costs 987654.')
        self.client.force_login(self.owner)

    def make_source(self, user, title, text):
        source = ingest_source(user, {'title': title, 'kind':'procedure', 'license':'Company authored', 'rights_confirmed':True}, [('text', text)])
        source.status = 'verified'
        source.save()
        return source

    def ask(self, question='How should we plan solar installation?', conversation_id=None, path='/accounting/', key=None):
        return self.client.post(API + 'conversations/', json.dumps({'path':path, 'question':question,
            'conversation_id':conversation_id, 'request_key':str(key or uuid.uuid4())}), content_type='application/json')

    def finish(self, response):
        self.assertEqual(response.status_code, 202, response.content)
        self.assertTrue(process_one())
        job = AIJob.all_companies.get(pk=response.json()['job_id'])
        self.assertEqual(job.status, 'completed', job.error)
        self.assertEqual(job.payload, {})
        return job

    def test_staff_can_complete_bot_job_without_financial_ai_access(self):
        self.colleague.role = 'staff'
        self.colleague.save()
        self.client.force_login(self.colleague)
        job = self.finish(self.ask(question='Hello', path='/academy/'))
        self.assertEqual(job.result['provider'], 'conversation')

    def test_greeting_and_thanks_are_conversation_without_retrieval(self):
        for path in ['/academy/', '/accounting/', '/tasks/']:
            first = self.ask(question='Hello', path=path)
            job = self.finish(first)
            self.assertEqual(job.result['provider'], 'conversation')
            self.assertIn('Hello!', job.result['answer'])
            self.assertEqual(job.result['sources'], [])
            followup = self.finish(self.ask(question='Thank you', path=path, conversation_id=first.json()['conversation_id']))
            self.assertIn('welcome', followup.result['answer'])

    def test_diagnostic_evidence_is_private_to_current_learner(self):
        from apps.academy.models import Diagnostic, DiagnosticSubmission
        diagnostic = Diagnostic.objects.create(slug='pm-diagnostic', title='Diagnostic')
        DiagnosticSubmission.all_companies.create(company=self.alpha, user=self.owner, diagnostic=diagnostic,
            diagnostic_version=1, answers={'marketing': 'needs help'}, total_score=25)
        DiagnosticSubmission.all_companies.create(company=self.beta, user=self.other, diagnostic=diagnostic,
            diagnostic_version=1, answers={'secret': 'BETA SECRET'}, total_score=99)
        records, _, _ = evidence(self.owner, self.bot, 'academy', 'Explain my diagnostic')
        text = json.dumps(records)
        self.assertIn('needs help', text)
        self.assertNotIn('BETA SECRET', text)

    def test_company_sources_and_private_conversations(self):
        response = self.ask()
        job = self.finish(response)
        self.assertIn('Alpha solar', json.dumps(job.result))
        self.assertNotIn('BETA SECRET', json.dumps(job.result))
        for user in [self.other, self.colleague]:
            self.client.force_login(user)
            self.assertEqual(self.client.get(API + f"conversations/{response.json()['conversation_id']}/").status_code, 404)
            self.assertEqual(self.client.get(API + 'activity/').json()['messages'], [])

    def test_work_is_visible_after_navigating_to_another_page(self):
        response = self.ask()
        self.assertEqual(self.client.get('/ai/studio/page-bots/').status_code, 200)
        pending = self.client.get(API + 'activity/').json()['messages'][0]
        self.assertEqual(pending['status'], 'queued')
        self.finish(response)
        data = self.client.get(API + f"conversations/{response.json()['conversation_id']}/").json()
        self.assertEqual(data['messages'][0]['status'], 'completed')

    def test_idempotency_and_overlapping_followups(self):
        key = uuid.uuid4()
        first = self.ask(key=key)
        duplicate = self.ask(key=key)
        self.assertEqual(first.json()['job_id'], duplicate.json()['job_id'])
        self.assertEqual(BotMessage.objects.count(), 1)
        self.assertEqual(self.ask(question='Different input', key=key).status_code, 400)
        self.assertEqual(self.ask(conversation_id=first.json()['conversation_id']).status_code, 400)
        self.finish(first)
        self.assertEqual(self.ask(conversation_id=first.json()['conversation_id']).status_code, 202)

    @patch('functionalities.ai.small_rag.complete', return_value={'answer':'Review the site survey.', 'provider':'test'})
    def test_followup_uses_prior_topic_and_fresh_sources(self, model):
        first = self.ask()
        self.finish(first)
        self.bot.generate_explanation = True
        self.bot.save()
        second = self.ask(question='And what should we do next?', conversation_id=first.json()['conversation_id'])
        self.finish(second)
        context = model.call_args.args[0]
        self.assertEqual(context['conversation'][0]['question'], 'How should we plan solar installation?')
        self.assertIn('site survey', json.dumps(context['sources']))

    @patch('functionalities.ai.ollama.call')
    def test_no_model_call_without_matching_knowledge(self, model):
        self.bot.capabilities = ['knowledge']
        self.bot.generate_explanation = True
        self.bot.save()
        job = self.finish(self.ask(question='Explain quantum entanglement'))
        self.assertIn('could not find supporting', job.result['answer'])
        model.assert_not_called()

    @patch('functionalities.ai.ollama.call', return_value={'message':{'content':'Review the solar site survey [C1].'}})
    def test_tinyllama_receives_only_retrieved_context_and_admin_instructions(self, call):
        self.bot.generate_explanation = True
        self.bot.instructions = 'Help plan solar installations.'
        self.bot.save()
        # Use the actual source identifier; the transport mock is the only substitute.
        call.return_value = {'message': {'content': 'Review the site survey [C' + str(self.source.chunks.first().pk) + '].'}}
        job = self.finish(self.ask())
        self.assertEqual(job.result['provider'], 'ollama_tinyllama_rag')
        body = call.call_args.args[1]
        self.assertEqual(body['model'], 'tinyllama:latest')
        self.assertIn('Help plan solar installations', body['messages'][0]['content'])
        self.assertNotIn('BETA SECRET', json.dumps(body))

    def test_configuration_admin_only_and_company_agent_boundary(self):
        foreign = Agent.objects.create(company=self.beta, name='Foreign', objective='Secret')
        data = {'page':'accounting', 'name':'Accounting companion', 'greeting':'Hello',
            'capabilities':['financial'], 'agent':foreign.pk, 'model':'tinyllama:latest', 'retrieval_limit':5}
        self.assertEqual(self.client.put(API + 'configuration/', json.dumps(data), content_type='application/json').status_code, 400)
        data['agent'] = None
        self.assertEqual(self.client.put(API + 'configuration/', json.dumps(data), content_type='application/json').status_code, 200)
        self.assertEqual(configuration(self.owner, 'accounting').name, 'Accounting companion')
        self.client.force_login(self.colleague)
        self.assertEqual(self.client.get(API + 'configuration/').status_code, 403)

    def test_invalid_settings_rejected(self):
        for extra in [{'retrieval_limit':999}, {'page':'made-up'}, {'capabilities':['raw_sql']}, {'model':'bad model'}]:
            data = {'page':'general', 'capabilities':['profile'], 'retrieval_limit':5, **extra}
            self.assertEqual(self.client.put(API + 'configuration/', json.dumps(data), content_type='application/json').status_code, 400)

    def test_disabled_bot_and_revoked_access_checked_at_worker_time(self):
        response = self.ask()
        self.bot.enabled = False
        self.bot.save()
        self.assertTrue(process_one())
        job = AIJob.all_companies.get(pk=response.json()['job_id'])
        self.assertEqual(job.status, 'retrying')
        self.assertEqual(job.result, {})
        self.assertEqual(self.ask().status_code, 400)

    def test_queued_job_cannot_read_after_ai_access_is_revoked(self):
        response = self.ask()
        UserToolAccess.objects.create(company=self.alpha, user=self.owner, tool='bot', level='none', granted_by=self.owner)
        process_one()
        job = AIJob.all_companies.get(pk=response.json()['job_id'])
        self.assertEqual(job.status, 'retrying')
        self.assertEqual(job.result, {})

    def test_cross_page_and_external_paths_rejected(self):
        first = self.ask()
        self.finish(first)
        self.assertEqual(self.ask(path='/ai/studio/', conversation_id=first.json()['conversation_id']).status_code, 400)
        for path in ['https://example.org/', '//example.org/', '/api/v1/ai/studio/context/', '/accounts/login/']:
            self.assertEqual(self.ask(path=path).status_code, 400)

    def test_agent_source_selection_and_review_revocation(self):
        excluded = self.make_source(self.owner, 'Excluded source', 'Solar warranty replacement instructions.')
        agent = Agent.objects.create(company=self.alpha, name='Existing agent', objective='Keep existing workflow', tools=['knowledge'])
        AgentSource.objects.create(company=self.alpha, agent=agent, source=self.source)
        self.bot.agent = agent
        self.bot.save()
        response = self.ask()
        job = self.finish(response)
        self.assertNotIn('Excluded source', json.dumps(job.result))
        self.source.status = 'rejected'
        self.source.save()
        history = self.client.get(API + f"conversations/{response.json()['conversation_id']}/").json()
        self.assertTrue(history['messages'][0]['result']['access_changed'])
        self.assertEqual(history['messages'][0]['result']['sources'], [])
        self.assertTrue(Agent.objects.filter(pk=agent.pk).exists())

    def test_financial_permissions_and_historical_access(self):
        self.bot.capabilities = ['financial', 'knowledge']
        self.bot.save()
        first = self.ask()
        self.finish(first)
        UserToolAccess.objects.create(company=self.alpha, user=self.owner, tool='accounting', level='none', granted_by=self.owner)
        history = self.client.get(API + f"conversations/{first.json()['conversation_id']}/").json()
        self.assertTrue(history['messages'][0]['result']['access_changed'])
        self.assertEqual(self.ask().status_code, 403)

    def test_ai_view_access_can_chat_but_cannot_configure(self):
        UserToolAccess.objects.create(company=self.alpha, user=self.colleague, tool='ai', level='view', granted_by=self.owner)
        self.client.force_login(self.colleague)
        self.finish(self.ask())
        self.assertEqual(self.client.put(API + 'configuration/', '{}', content_type='application/json').status_code, 403)

    def test_funding_uses_saved_profile_and_only_available_published_opportunities(self):
        self.bot.capabilities = ['profile', 'funding']
        self.bot.save()
        BusinessProfile.objects.create(company=self.alpha, business_description='Solar energy installation business')
        good = FundingOpportunity.objects.create(slug='page-solar', title='Solar energy grant', provider='Test fund',
            description='Renewable energy solar installers', eligibility='Check supplier registration',
            is_published=True, application_url='https://example.org/solar', source_status='open')
        for slug, published, date in [('expired', True, timezone.localdate()-timedelta(days=1)), ('unpublished', False, None)]:
            FundingOpportunity.objects.create(slug=slug, title='Solar SECRET ' + slug, provider='Test fund',
                description='Solar energy', is_published=published, closes_on=date)
        job = self.finish(self.ask(question='Find relevant energy funding', path='/academy/funding/'))
        self.assertIn('F:' + str(good.pk), json.dumps(job.result['sources']))
        self.assertNotIn('SECRET', json.dumps(job.result))
        self.assertIn('Confirm eligibility', job.result['answer'])
        self.assertIn('location', job.result['missing_profile_fields'])

    @patch('functionalities.ai.ollama.call')
    def test_no_funding_match_does_not_call_model(self, call):
        self.bot.capabilities = ['profile', 'funding']
        self.bot.generate_explanation = True
        self.bot.save()
        job = self.finish(self.ask(question='Find solar funding', path='/academy/funding/'))
        self.assertIn('could not find a matching opportunity', job.result['answer'])
        call.assert_not_called()

    def test_defaults_and_widget_are_additional_to_studio(self):
        response = self.client.get('/ai/studio/')
        self.assertContains(response, 'id="sme-page-bot"')
        self.assertContains(response, 'id="ask-form"')
        self.assertEqual(self.client.get('/ai/studio/page-bots/').status_code, 200)
        self.assertEqual(page_context(self.owner, '/academy/funding/'), 'funding')

    def test_company_context_saved_and_used_without_changing_other_company(self):
        data = {'business_description':'Solar installation and maintenance', 'industry':'Renewable energy',
            'location':'Gauteng', 'interests':'Need ZAR 50000 for equipment'}
        response = self.client.patch(API + 'company-profile/', json.dumps(data), content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content)
        profile = self.client.get(API + 'company-profile/').json()
        self.assertEqual(profile['interests'], data['interests'])
        self.beta.refresh_from_db()
        self.assertEqual(self.beta.interests, '')
        self.client.force_login(self.colleague)
        self.assertEqual(self.client.patch(API + 'company-profile/', json.dumps(data), content_type='application/json').status_code, 403)

    def test_workspace_records_scoped_and_revoked_document_hidden(self):
        from apps.documents.models import DocumentLibrary, Document
        self.bot.capabilities = ['operations']
        self.bot.save()
        own_library = DocumentLibrary.objects.create(company=self.alpha, owner=self.owner, name='My documents')
        other_library = DocumentLibrary.objects.create(company=self.alpha, owner=self.colleague, name='Private documents')
        document = Document.objects.create(company=self.alpha, library=own_library, owner=self.owner, title='Solar installation plan')
        Document.objects.create(company=self.alpha, library=other_library, owner=self.colleague, title='Solar secret colleague document')
        job = self.finish(self.ask(question='Find the solar installation document', path='/documents/'))
        self.assertIn('Solar installation plan', json.dumps(job.result))
        self.assertNotIn('secret colleague', json.dumps(job.result))
        document.deleted_at = timezone.now()
        document.save()
        result = self.client.get('/api/v1/ai/studio/jobs/' + str(job.pk) + '/').json()['result']
        self.assertTrue(result['access_changed'])

    @patch('functionalities.ai.small_rag.complete', return_value={'answer':'Review your company evidence.', 'provider':'test'})
    def test_unsaved_default_bot_reuses_all_current_adapters(self, model):
        self.bot.delete()
        job = self.finish(self.ask(question='Review our accounting revenue and solar installation'))
        self.assertEqual(job.result['provider'], 'test')
        self.assertIn('accounting', job.result['access_modules'])
