"""Integration checks for tenant boundaries, live calculations and agent execution."""
import io
import json
import tempfile
import uuid
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch, MagicMock
from cryptography.fernet import Fernet
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from apps.accounts.models import User, UserToolAccess
from apps.accounts.test_helpers import verified_user
from apps.companies.models import Company
from apps.companies.tenancy import company_context
from apps.accounting.models import Account, JournalLine, JournalEntry
from apps.billing.models import Invoice, InvoiceLine
from apps.clients.models import Client
from apps.ai.models import (AIConfiguration, AllowedWebsite, Agent, AgentSource, AgentWorkflow, WorkflowStep,
    KnowledgeSource, KnowledgeChunk, AgentRun, MaturityEvidence)
from functionalities.accounting.services import create_draft_entry, post_entry, reverse_entry
from functionalities.billing.services import issue_invoice, record_payment
from functionalities.ai.company_data import financial_snapshot
from functionalities.ai.knowledge import ingest_source, clean_pages, extract_upload
from functionalities.ai.providers import validate_completion
from functionalities.ai.studio import execute
from functionalities.ai.web_sources import validate_url, public_address, fetch_page, PageText, PinnedHTTPSConnection

API = '/api/v1/ai/studio/'


class StudioTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.alpha = Company.objects.create(name='Studio Alpha', slug='studio-alpha')
        cls.beta = Company.objects.create(name='Studio Beta', slug='studio-beta')
        cls.admin = verified_user(User.objects, username='owner', company=cls.alpha, role='admin')
        cls.other = verified_user(User.objects, username='owner', company=cls.beta, role='admin')
        cls.manager = verified_user(User.objects, username='manager', company=cls.alpha, role='director')
        cls.staff = verified_user(User.objects, username='staff', company=cls.alpha, role='staff')
        with company_context(cls.alpha):
            cls.bank = Account.objects.create(company=cls.alpha, code='100', name='Bank', account_type='asset', system_role='bank')
            cls.revenue = Account.objects.create(company=cls.alpha, code='400', name='Sales', account_type='revenue', system_role='sales_revenue')
            cls.receivables = Account.objects.create(company=cls.alpha, code='110', name='AR', account_type='asset', system_role='accounts_receivable')
            cls.vat = Account.objects.create(company=cls.alpha, code='210', name='VAT', account_type='liability', system_role='output_vat')
            cls.client_record = Client.objects.create(company=cls.alpha, name='Alpha client')
            cls.source = ingest_source(cls.admin, {'title': 'Alpha procedure', 'kind': 'procedure', 'license': 'Internal permission', 'rights_confirmed': True}, [('text', 'Alpha invoice collection procedure: review overdue balances every Friday. Reconcile customer payments and ledger records before issuing reminders.')])
            cls.source.status = 'verified'
            cls.source.reviewed_at = timezone.now()
            cls.source.reviewed_by = cls.admin
            cls.source.save()
            cls.agent = Agent.objects.create(company=cls.alpha, name='Alpha advisor', objective='Review invoice collection and ledger performance.', tools=['financial', 'knowledge', 'operations'])
            AgentSource.objects.create(company=cls.alpha, agent=cls.agent, source=cls.source)
            AIConfiguration.objects.create(company=cls.alpha, provider='local')
        with company_context(cls.beta):
            cls.beta_source = ingest_source(cls.other, {'title': 'BETA SECRET procedure', 'kind': 'procedure', 'license': 'Internal', 'rights_confirmed': True}, [('text', 'BETA SECRET invoice collection and revenue numbers must remain in Beta.')])
            cls.beta_source.status = 'verified'
            cls.beta_source.save()
            cls.beta_agent = Agent.objects.create(company=cls.beta, name='Beta secret advisor', objective='BETA SECRET', tools=['knowledge'])
            AgentSource.objects.create(company=cls.beta, agent=cls.beta_agent, source=cls.beta_source)

    def setUp(self):
        self.client.force_login(self.admin)

    def test_follow_up_keeps_topic_and_refreshes_company_financials(self):
        self.ledger_entry('1000')
        first=self.post('runs/',{'agent_id':self.agent.pk,'question':'Review invoice collection and ledger revenue','request_key':str(uuid.uuid4())}).json()
        self.ledger_entry('500')
        response=self.post('runs/',{'agent_id':self.agent.pk,'question':'Why is that?','parent_run_id':first['id'],'request_key':str(uuid.uuid4())})
        self.assertEqual(response.status_code,200,response.content)
        result=response.json()
        self.assertEqual(result['parent_run_id'],first['id'])
        self.assertTrue(result['result']['steps'][0]['query_plan']['uses_follow_up_context'])
        self.assertIn('1500',json.dumps(result['result']))
        self.assertNotIn('BETA SECRET',json.dumps(result))

    def test_other_company_cannot_continue_a_conversation(self):
        first=self.post('runs/',{'agent_id':self.agent.pk,'question':'Review invoice collection','request_key':str(uuid.uuid4())}).json()
        self.client.force_login(self.other)
        response=self.post('runs/',{'agent_id':self.beta_agent.pk,'question':'Why is that?','parent_run_id':first['id'],'request_key':str(uuid.uuid4())})
        self.assertEqual(response.status_code,404)

    def test_follow_up_does_not_override_unrelated_question_rejection(self):
        first=self.post('runs/',{'agent_id':self.agent.pk,'question':'Review invoice collection','request_key':str(uuid.uuid4())}).json()
        response=self.post('runs/',{'agent_id':self.agent.pk,'question':'Tell me the football score','parent_run_id':first['id'],'request_key':str(uuid.uuid4())})
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(response.json()['result']['provider'],'scope_router')

    @patch('functionalities.ai.studio.gemini_complete', side_effect=ValueError('Gemini HTTP 503'))
    @patch('functionalities.ai.ollama.call', side_effect=ValueError('Not enough memory'))
    def test_opted_in_fallback_completes_with_only_company_evidence(self, call, gemini):
        AIConfiguration.all_companies.filter(company=self.alpha).update(provider='gemini', allow_local_fallback=True)
        result = self.post('runs/', {'agent_id': self.agent.pk, 'question': 'Review invoice collection', 'request_key': str(uuid.uuid4())})
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(result.json()['result']['provider'], 'extractive_rag')
        self.assertNotIn('BETA SECRET', json.dumps(result.json()))
        self.assertIn('Alpha invoice', json.dumps(result.json()))

    @patch('functionalities.ai.studio.gemini_complete', side_effect=ValueError('Gemini HTTP 503'))
    @patch('functionalities.ai.ollama.call')
    def test_local_fallback_is_not_used_without_company_consent(self, call, gemini):
        AIConfiguration.all_companies.filter(company=self.alpha).update(provider='gemini', allow_local_fallback=False)
        result = self.post('runs/', {'agent_id': self.agent.pk, 'question': 'Review invoice collection', 'request_key': str(uuid.uuid4())})
        self.assertEqual(result.status_code, 422)
        call.assert_not_called()

    def post(self, path, data):
        return self.client.post(API + path, data=json.dumps(data), content_type='application/json')

    def patch(self, path, data):
        return self.client.patch(API + path, data=json.dumps(data), content_type='application/json')

    def ledger_entry(self, amount='1000', posted=True, entry_date=None):
        with company_context(self.alpha):
            entry = create_draft_entry(date=entry_date or timezone.localdate(), description='Alpha sale', user=self.admin,
                lines=[{'account': self.bank, 'debit': Decimal(amount)}, {'account': self.revenue, 'credit': Decimal(amount)}])
            return post_entry(entry=entry) if posted else entry

    def test_workspace_and_navigation_present(self):
        response = self.client.get('/ai/studio/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Company &amp; Compliance')
        self.assertContains(self.client.get('/academy/'), '/ai/studio/')

    def test_authentication_and_revoked_tool_enforced(self):
        self.client.logout()
        self.assertIn(self.client.get(API + 'agents/').status_code, [401, 403])
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(API + 'context/').status_code, 403)
        UserToolAccess.objects.create(company=self.alpha, user=self.admin, tool='ai', level='none', granted_by=self.admin)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(API + 'agents/').status_code, 403)

    def test_lists_and_object_ids_cannot_cross_companies(self):
        self.assertNotIn('BETA SECRET', self.client.get(API + 'sources/').content.decode())
        for path in [f'agents/{self.beta_agent.pk}/', f'sources/{self.beta_source.pk}/']:
            self.assertEqual(self.client.get(API + path).status_code, 404)
        response = self.post('runs/', {'agent_id': self.beta_agent.pk, 'question': 'Review invoice collections', 'request_key': str(uuid.uuid4())})
        self.assertEqual(response.status_code, 404)

    def test_token_authentication_scopes_company(self):
        from rest_framework.authtoken.models import Token
        token = Token.objects.create(user=self.admin)
        self.client.logout()
        response = self.client.get(API + 'agents/', HTTP_AUTHORIZATION='Token ' + token.key)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('Beta secret', response.content.decode())

    def test_foreign_source_and_workflow_rejected(self):
        response = self.post('agents/', {'name': 'Cross source', 'objective': 'Test', 'tools': ['knowledge'], 'source_ids': [self.beta_source.pk]})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.post('workflows/', {'name': 'Cross workflow', 'agent_ids': [self.beta_agent.pk]}).status_code, 400)
        with company_context(self.alpha), self.assertRaises(ValidationError):
            AgentSource.objects.create(company=self.alpha, agent=self.agent, source=self.beta_source)

    def test_live_ledger_excludes_drafts_and_handles_reversal(self):
        entry = self.ledger_entry('1000')
        self.ledger_entry('9999', posted=False)
        self.assertEqual(financial_snapshot(self.admin, self.alpha.pk)['periods'][-1]['revenue'], '1000.00')
        with company_context(self.alpha):
            reverse_entry(entry=entry, reversal_date=timezone.localdate(), user=self.admin)
        self.assertEqual(financial_snapshot(self.admin, self.alpha.pk)['periods'][-1]['revenue'], '0.00')

    def test_live_changes_are_pulled_without_financial_copy(self):
        self.ledger_entry('1200')
        first = self.post('runs/', {'agent_id': self.agent.pk, 'question': 'Review ledger revenue and invoice collection', 'request_key': str(uuid.uuid4())})
        self.assertEqual(first.status_code, 200, first.content)
        self.ledger_entry('300')
        second = self.client.get(API + 'context/').json()
        self.assertEqual(second['data']['periods'][-1]['revenue'], '1500.00')
        self.assertEqual(first.json()['result']['steps'][0]['tools']['financial']['periods'][-1]['revenue'], '1200.00')

    def test_billing_separates_currency_vat_payments_and_does_not_double_count(self):
        with company_context(self.alpha):
            for currency, price in [('ZAR', 1000), ('USD', 100)]:
                invoice = Invoice.objects.create(company=self.alpha, client=self.client_record, created_by=self.admin, due_date=timezone.localdate() - timedelta(days=1), currency=currency)
                InvoiceLine.objects.create(company=self.alpha, invoice=invoice, description='Service', quantity=1, unit_price=price, tax_rate=15)
                # USD invoice is deliberately unposted: the host journal has no currency column.
                if currency == 'ZAR':
                    invoice = issue_invoice(invoice=invoice)
                    record_payment(invoice=invoice, amount=Decimal('500'), paid_on=timezone.localdate(), user=self.admin)
                else:
                    invoice.status = 'issued'
                    invoice.save()
        snapshot = financial_snapshot(self.admin, self.alpha.pk)
        self.assertEqual(snapshot['periods'][-1]['revenue'], '1000.00')
        self.assertEqual(snapshot['billing_by_currency']['ZAR']['outstanding'], '650.00')
        self.assertEqual(snapshot['billing_by_currency']['USD']['outstanding'], '115.00')

    def test_underlying_permission_restrictions_and_history_redaction(self):
        self.ledger_entry('1000')
        result = self.post('runs/', {'agent_id': self.agent.pk, 'question': 'Review ledger', 'request_key': str(uuid.uuid4())}).json()
        UserToolAccess.objects.create(company=self.alpha, user=self.admin, tool='accounting', level='none', granted_by=self.admin)
        snapshot = self.client.get(API + 'context/').json()
        self.assertEqual(snapshot['data']['periods'], [])
        history = self.client.get(API + f"runs/{result['id']}/").json()
        self.assertEqual(history['result'], {})

    def test_pending_rejected_and_unselected_sources_excluded(self):
        self.source.status = 'pending'
        self.source.save()
        result = execute(self.admin, question='invoice collection', request_key=uuid.uuid4(), agent=self.agent)
        self.assertEqual(result.result['steps'][0]['sources'], [])
        self.source.status = 'rejected'
        self.source.save()
        result = execute(self.admin, question='invoice collection', request_key=uuid.uuid4(), agent=self.agent)
        self.assertEqual(result.result['steps'][0]['sources'], [])

    def test_text_upload_review_and_retrieval(self):
        data = {'title': 'Clean finance textbook', 'kind': 'textbook', 'author': 'Synthetic Author', 'source_url': 'https://example.org/book', 'license': 'Original synthetic test text', 'rights_confirmed': 'true',
            'file': SimpleUploadedFile('guide.txt', b'Page 12\nInvoice collection should be reconciled with the ledger.\nChapter 1 ........ 4', content_type='text/plain')}
        response = self.client.post(API + 'sources/upload/', data)
        self.assertEqual(response.status_code, 201, response.content)
        source = response.json()
        self.assertEqual(source['status'], 'pending')
        self.assertNotIn('Page 12', source['cleaned_text'])
        self.assertNotIn('........', source['cleaned_text'])
        self.assertGreater(source['cleaning_report']['noise_lines_removed'], 0)
        review = self.post(f"sources/{source['id']}/review/", {'status': 'verified', 'review_notes': 'Reviewed synthetic provenance and cleaned body; suitable for testing.'})
        self.assertEqual(review.status_code, 200)
        self.assertEqual(self.patch(f'agents/{self.agent.pk}/', {'source_ids': [source['id']]}).status_code, 200)
        result = execute(self.admin, question='invoice collection ledger', request_key=uuid.uuid4(), agent=self.agent)
        self.assertEqual(result.status, 'completed', result.error)
        self.assertEqual(result.result['steps'][0]['sources'][0]['title'], 'Clean finance textbook')

    def test_manager_cannot_verify_sources_or_change_cloud_policy(self):
        self.client.force_login(self.manager)
        self.assertEqual(self.patch('configuration/', {'allow_cloud_data': True}).status_code, 403)
        self.assertEqual(self.post(f'sources/{self.source.pk}/review/', {'status': 'verified', 'review_notes': 'Manager review attempt'}).status_code, 403)
        self.assertEqual(self.post('websites/', {'hostname': 'example.org'}).status_code, 403)

    def test_rights_and_file_validation(self):
        data = {'title': 'No rights', 'kind': 'procedure', 'license': 'Unknown', 'rights_confirmed': 'false', 'file': SimpleUploadedFile('x.txt', b'Text')}
        self.assertEqual(self.client.post(API + 'sources/upload/', data).status_code, 400)
        with self.assertRaises(ValueError):
            extract_upload(SimpleUploadedFile('script.exe', b'not a document'))
        with self.assertRaises(ValueError):
            clean_pages([('page 1', '')])

    def test_pdf_and_docx_extraction(self):
        import zipfile
        from reportlab.pdfgen import canvas
        buffer = io.BytesIO()
        document = canvas.Canvas(buffer)
        document.drawString(40, 700, 'Invoice collection and financial controls.')
        document.save()
        pages = extract_upload(SimpleUploadedFile('test.pdf', buffer.getvalue()))
        self.assertIn('Invoice collection', pages[0][1])
        docx = io.BytesIO()
        with zipfile.ZipFile(docx, 'w') as archive:
            archive.writestr('word/document.xml', '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Company procedures</w:t></w:r></w:p></w:body></w:document>')
        self.assertIn('Company procedures', extract_upload(SimpleUploadedFile('test.docx', docx.getvalue()))[0][1])

    def test_repeated_page_margins_removed_without_destroying_body(self):
        pages = [(f'page {i}', f'FINANCE TEXTBOOK\nUnique paragraph {i} about invoice collections.\nPublisher footer\n{i}') for i in range(1, 4)]
        cleaned, report = clean_pages(pages)
        self.assertEqual(len(cleaned), 3)
        self.assertNotIn('FINANCE TEXTBOOK', cleaned[0][1])
        self.assertIn('Unique paragraph 1', cleaned[0][1])

    def test_idempotent_run_and_collision_rejected(self):
        key = str(uuid.uuid4())
        payload = {'agent_id': self.agent.pk, 'question': 'Review invoice collection', 'request_key': key}
        first, second = self.post('runs/', payload), self.post('runs/', payload)
        self.assertEqual(first.status_code, 200, first.content)
        self.assertEqual(first.json()['id'], second.json()['id'])
        self.assertEqual(AgentRun.objects.filter(request_key=key).count(), 1)
        self.assertEqual(self.post('runs/', {**payload, 'question': 'Different question'}).status_code, 400)

    def test_disabled_agent_and_ordered_workflow(self):
        response = self.post('workflows/', {'name': 'Review sequence', 'agent_ids': [self.agent.pk]})
        self.assertEqual(response.status_code, 201, response.content)
        result = self.post('runs/', {'workflow_id': response.json()['id'], 'question': 'Review invoice collection', 'request_key': str(uuid.uuid4())})
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(result.json()['result']['steps'][0]['agent_id'], self.agent.pk)
        self.agent.enabled = False
        self.agent.save()
        run = execute(self.admin, question='Review collection', request_key=uuid.uuid4(), agent=self.agent)
        self.assertEqual(run.status, 'failed')

    def test_run_history_is_private_to_requester(self):
        run = execute(self.admin, question='Review collection', request_key=uuid.uuid4(), agent=self.agent)
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(API + f'runs/{run.pk}/').status_code, 404)

    @override_settings(COMPANY_INTEGRATION_ENCRYPTION_KEY=Fernet.generate_key().decode())
    def test_provider_key_encrypted_and_never_returned(self):
        response = self.patch('configuration/', {'api_key': 'test-private-provider-key', 'provider': 'gemini', 'model': 'available-model', 'allow_cloud_data': True})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertNotIn('test-private-provider-key', response.content.decode())
        self.assertTrue(response.json()['has_api_key'])
        self.assertNotIn('test-private-provider-key', AIConfiguration.objects.get(company=self.alpha).encrypted_key)
        self.patch('configuration/', {'clear_api_key': True})
        self.assertFalse(self.client.get(API + 'configuration/').json()['has_api_key'])

    def test_cloud_requires_opt_in_and_no_silent_fallback(self):
        self.patch('configuration/', {'provider': 'gemini', 'model': 'available-model', 'allow_cloud_data': False})
        result = self.post('runs/', {'agent_id': self.agent.pk, 'question': 'Review invoice', 'request_key': str(uuid.uuid4())})
        self.assertEqual(result.status_code, 422)
        self.assertIn('cloud data processing', result.json()['error'])
        self.assertEqual(result.json()['result'], {})

    def test_provider_citations_reject_invented_evidence(self):
        with self.assertRaises(ValueError):
            validate_completion({'answer': 'Fake', 'recommendations': [], 'citations': ['made-up']}, {'C1'})
        self.assertEqual(validate_completion({'answer': 'Review source', 'recommendations': [{'text': 'Review', 'citations': ['C1']}], 'citations': ['C1']}, {'C1'})['provider'], 'gemini')

    def test_view_only_permission_blocks_agent_writes_and_runs(self):
        UserToolAccess.objects.create(company=self.alpha, user=self.admin, tool='ai', level='view', granted_by=self.admin)
        self.assertEqual(self.client.get(API + 'agents/').status_code, 200)
        self.assertEqual(self.post('agents/', {'name': 'Not allowed'}).status_code, 403)
        self.assertEqual(self.post('runs/', {'agent_id': self.agent.pk, 'question': 'Review', 'request_key': str(uuid.uuid4())}).status_code, 403)

    def test_maturity_never_invents_unknown_qualitative_scores(self):
        self.agent.tools = ['maturity']
        self.agent.save()
        run = execute(self.admin, question='Assess business maturity', request_key=uuid.uuid4(), agent=self.agent)
        self.assertEqual(run.result['steps'][0]['tools']['maturity']['stage'], 'Insufficient evidence')


class WebsitePolicyTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(name='Web policy', slug='web-policy')
        AIConfiguration.objects.create(company=self.company, web_enabled=True)
        AllowedWebsite.objects.create(company=self.company, hostname='example.org')

    def test_exact_hostname_scheme_port_credentials_and_ip_checks(self):
        for url in ['http://example.org/', 'https://example.org.attacker.com/', 'https://sub.example.org/', 'https://example.org:8443/', 'https://x:y@example.org/', 'https://127.0.0.1/', 'https://example.org\\@127.0.0.1/']:
            with self.subTest(url=url), self.assertRaises(ValueError):
                validate_url(url, self.company.pk)
        self.assertEqual(validate_url('https://example.org/public?q=guide', self.company.pk)[1], 'example.org')

    @patch('functionalities.ai.web_sources.socket.getaddrinfo')
    def test_all_dns_addresses_checked(self, resolve):
        for address in ['127.0.0.1', '10.0.0.1', '169.254.169.254', '::1', '::ffff:8.8.8.8']:
            resolve.return_value = [(2, 1, 6, '', (address, 443))]
            with self.subTest(address=address), self.assertRaises(ValueError):
                public_address('example.org')
        resolve.return_value = [(2, 1, 6, '', ('8.8.8.8', 443)), (2, 1, 6, '', ('10.0.0.1', 443))]
        with self.assertRaises(ValueError):
            public_address('example.org')

    @patch('functionalities.ai.web_sources.public_address', return_value='8.8.8.8')
    @patch('functionalities.ai.web_sources.PinnedHTTPSConnection')
    def test_redirect_to_unapproved_host_blocked(self, connection, resolve):
        response = connection.return_value.getresponse.return_value
        response.status = 302
        response.getheader.return_value = 'https://attacker.example/'
        with self.assertRaises(ValueError):
            fetch_page('https://example.org/', self.company.pk)
        self.assertEqual(connection.call_count, 1)

    @patch('functionalities.ai.web_sources.public_address', return_value='8.8.8.8')
    @patch('functionalities.ai.web_sources.PinnedHTTPSConnection')
    def test_allowed_html_fetch_removes_navigation_and_scripts(self, connection, resolve):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.getheader.side_effect = ['text/html', 'identity']
        response.read1.side_effect = [b'<nav>Noise</nav><script>bad()</script><p>Invoice collection guide</p>', b'']
        url, text = fetch_page('https://example.org/', self.company.pk)
        self.assertIn('Invoice collection guide', text)
        self.assertNotIn('Noise', text)
        self.assertNotIn('bad()', text)

    def test_website_policy_company_specific(self):
        other = Company.objects.create(name='No websites', slug='no-websites')
        with self.assertRaises(ValueError):
            validate_url('https://example.org/', other.pk)


class SeedTests(TestCase):
    @override_settings(DEBUG=True)
    def test_seed_is_idempotent_and_isolated(self):
        with tempfile.TemporaryDirectory() as directory, override_settings(BASE_DIR=directory):
            call_command('seed_sme_bot', stdout=io.StringIO())
            first = (Invoice.all_companies.count(), JournalEntry.all_companies.count(), KnowledgeSource.all_companies.count(), Agent.all_companies.count())
            call_command('seed_sme_bot', stdout=io.StringIO())
            self.assertEqual(first, (Invoice.all_companies.count(), JournalEntry.all_companies.count(), KnowledgeSource.all_companies.count(), Agent.all_companies.count()))
            self.assertEqual(Invoice.all_companies.filter(company__slug='sme-bot-alpha').count(), 7)
            self.assertEqual(Invoice.all_companies.filter(company__slug='sme-bot-beta').count(), 7)

    @override_settings(DEBUG=False)
    def test_seed_refuses_production(self):
        from django.core.management.base import CommandError
        with self.assertRaises(CommandError):
            call_command('seed_sme_bot', stdout=io.StringIO())
