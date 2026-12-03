import io
import json
import uuid
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from apps.ai.models import (BusinessProfile, TurnoverDeclaration, BusinessDataRevision, ComplianceRule, ComplianceRecord, Agent, KnowledgeSource)
from apps.accounts.models import User
from apps.accounts.test_helpers import verified_user
from apps.companies.models import Company
from apps.companies.tenancy import company_context
from functionalities.ai.compliance import seed_rules, compliance_snapshot
from functionalities.ai.knowledge import ingest_source

API = '/api/v1/ai/studio/'


class ComplianceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_rules()
        cls.company = Company.objects.create(name='Compliance Alpha', slug='compliance-alpha')
        cls.other_company = Company.objects.create(name='Compliance Beta', slug='compliance-beta')
        cls.admin = verified_user(User.objects, company=cls.company, username='admin', role='admin')
        cls.other_admin = verified_user(User.objects, company=cls.other_company, username='admin', role='admin')
        cls.manager = verified_user(User.objects, company=cls.company, username='manager', role='director')
        cls.agent = Agent.objects.create(company=cls.company, name='Compliance test advisor', objective='Assess compliance using official sources.', tools=['compliance'])

    def setUp(self):
        from apps.ai.models import AIConfiguration
        AIConfiguration.objects.create(company=self.company, provider='local')
        self.client.force_login(self.admin)

    def post(self, path, data):
        return self.client.post(API + path, data=json.dumps(data), content_type='application/json')

    def patch(self, path, data):
        return self.client.patch(API + path, data=json.dumps(data), content_type='application/json')

    def declaration(self, amount='2400000', **extra):
        today = timezone.localdate()
        return TurnoverDeclaration.objects.create(company=self.company, period_start=today - timedelta(days=365), period_end=today,
            annual_turnover=Decimal('99999999'), taxable_supplies_12m=amount, expected_taxable_supplies_12m=amount, declared_by=self.admin, **extra)

    def profile(self, **extra):
        return BusinessProfile.objects.create(company=self.company, entity_type='private_company', country='ZA', **extra)

    def check(self, code):
        return next(item for item in compliance_snapshot(self.admin, self.company.pk)['checks'] if item['code'] == code)

    def test_official_reference_catalogue_is_seeded(self):
        response = self.client.get(API + 'compliance-rules/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 6)
        self.assertEqual(ComplianceRule.objects.get(code='za-vat-registration').parameters['threshold_zar'], '2300000.00')

    def test_missing_profile_is_unknown(self):
        self.assertTrue(all(item['finding'] == 'needs_information' for item in compliance_snapshot(self.admin, self.company.pk)['checks']))

    def test_complete_saved_details_are_distinct_from_missing_filing_records(self):
        today = timezone.localdate()
        self.profile(legal_name='Saved Alpha', incorporation_date=today-timedelta(days=365), financial_year_end=today-timedelta(days=30),
            employee_count=8, employees_24h_month=True, processes_personal_data=True, vat_registered=False)
        self.declaration('12.00')
        snapshot = compliance_snapshot(self.admin,self.company.pk)
        self.assertEqual(snapshot['missing_details'],[])
        self.assertEqual(snapshot['company_details']['legal_name'],'Saved Alpha')
        self.assertEqual(snapshot['company_details']['employee_count'],8)
        check = next(item for item in snapshot['checks'] if item['code']=='za-itr14')
        self.assertEqual(check['finding'],'action_required')
        self.assertFalse(check['record_present'])
        self.assertFalse(check['evidence_period_current'])
        from functionalities.ai.response_presentation import presentation
        answer = presentation({'tools':{'compliance':snapshot},'sources':[]})['answer']
        self.assertIn('All company fields required by this screening are filled in',answer)
        self.assertNotIn('Fill in the missing information',answer)

    def test_vat_threshold_boundary_uses_taxable_supplies_not_turnover(self):
        self.profile(vat_registered=False)
        declaration = self.declaration('2300000.00')
        self.assertFalse(self.check('za-vat-registration')['applicable'])
        declaration.taxable_supplies_12m = Decimal('2300000.01')
        declaration.save()
        self.assertTrue(self.check('za-vat-registration')['applicable'])
        self.assertEqual(self.check('za-vat-registration')['finding'], 'action_required')

    def test_annual_turnover_alone_does_not_trigger_vat(self):
        self.profile(vat_registered=False)
        self.declaration(None)
        self.assertIsNone(self.check('za-vat-registration')['applicable'])

    def test_stale_foreign_currency_and_missing_expected_supplies(self):
        self.profile(vat_registered=False)
        declaration = self.declaration('9000000', currency='USD')
        self.assertIsNone(self.check('za-vat-registration')['applicable'])
        declaration.currency = 'ZAR'
        declaration.period_end = timezone.localdate() - timedelta(days=120)
        declaration.save()
        self.assertIsNone(self.check('za-vat-registration')['applicable'])

    def test_registered_vat_not_automatically_deregistered_below_threshold(self):
        self.profile(vat_registered=True)
        self.declaration('1000')
        self.assertTrue(self.check('za-vat-registration')['applicable'])
        self.assertEqual(self.check('za-vat-registration')['finding'], 'action_required')

    def test_jurisdiction_and_entity_scoping(self):
        profile = self.profile()
        self.assertTrue(self.check('za-cipc-annual-return')['applicable'])
        profile.entity_type = 'sole_trader'
        profile.save()
        self.assertFalse(self.check('za-cipc-annual-return')['applicable'])
        profile.country = 'ZW'
        profile.save()
        self.assertIsNone(self.check('za-cipc-annual-return')['applicable'])

    def test_expired_rule_fails_to_unknown(self):
        self.profile()
        rule = ComplianceRule.objects.get(code='za-cipc-annual-return')
        rule.review_due_on = timezone.localdate() - timedelta(days=1)
        rule.save()
        self.assertIsNone(self.check('za-cipc-annual-return')['applicable'])

    def test_profile_and_turnover_edit_history(self):
        first = self.patch('business-profile/', {'legal_name': 'Alpha Incorporated', 'entity_type': 'private_company', 'employee_count': 5})
        self.assertEqual(first.status_code, 200, first.content)
        second = self.patch('business-profile/', {'employee_count': 8})
        self.assertEqual(second.status_code, 200)
        changes = BusinessDataRevision.objects.filter(company=self.company, record_type='businessprofile')
        self.assertEqual(changes.count(), 2)
        self.assertEqual(changes.first().before['employee_count'], 5)
        self.assertEqual(changes.first().after['employee_count'], 8)

    def test_declaration_validation_and_duplicate_detection(self):
        today = timezone.localdate()
        payload = {'period_start': (today - timedelta(days=365)).isoformat(), 'period_end': today.isoformat(), 'annual_turnover': '3000000.00', 'currency': 'ZAR'}
        response = self.post('turnover-declarations/', payload)
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(self.post('turnover-declarations/', payload).status_code, 400)
        self.assertEqual(self.post('turnover-declarations/', {**payload, 'annual_turnover': '-1'}).status_code, 400)
        self.assertEqual(self.post('turnover-declarations/', {**payload, 'period_start': today.isoformat()}).status_code, 400)

    def test_company_json_import_and_atomic_rollback(self):
        today = timezone.localdate()
        payload = {'profile': {'legal_name': 'Imported Alpha', 'entity_type': 'private_company'}, 'annual_declarations': [{'period_start': (today - timedelta(days=365)).isoformat(), 'period_end': today.isoformat(), 'annual_turnover': '1250000.00', 'currency': 'ZAR'}]}
        response = self.client.post(API + 'import-business-details/', {'file': SimpleUploadedFile('details.json', json.dumps(payload).encode())})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(TurnoverDeclaration.objects.get(company=self.company).annual_turnover, Decimal('1250000'))
        payload['profile']['legal_name'] = 'Must roll back'
        payload['annual_declarations'][0]['annual_turnover'] = '-5'
        response = self.client.post(API + 'import-business-details/', {'file': SimpleUploadedFile('details.json', json.dumps(payload).encode())})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(BusinessProfile.objects.get(company=self.company).legal_name, 'Imported Alpha')

    def test_import_rejects_foreign_company_ids_and_bad_dates(self):
        payload = {'profile': {'company_id': self.other_company.pk}}
        self.assertEqual(self.client.post(API + 'import-business-details/', {'file': SimpleUploadedFile('details.json', json.dumps(payload).encode())}).status_code, 400)
        payload = {'annual_declarations': [{'period_start': 'invalid', 'period_end': 'invalid', 'annual_turnover': '1'}]}
        self.assertEqual(self.client.post(API + 'import-business-details/', {'file': SimpleUploadedFile('details.json', json.dumps(payload).encode())}).status_code, 400)

    def test_tracking_requires_verified_company_evidence(self):
        self.profile()
        rule = ComplianceRule.objects.get(code='za-cipc-annual-return')
        self.assertEqual(self.post('compliance-records/', {'rule_id': rule.pk, 'status': 'evidenced'}).status_code, 400)
        with company_context(self.company):
            source = ingest_source(self.admin, {'title': 'Filing receipt', 'kind': 'procedure', 'license': 'Internal', 'rights_confirmed': True}, [('text', 'Synthetic filing confirmation for testing.')])
        self.assertEqual(self.post('compliance-records/', {'rule_id': rule.pk, 'status': 'evidenced', 'evidence_id': source.pk}).status_code, 400)
        source.status = 'verified'
        source.save()
        profile = BusinessProfile.objects.get(company=self.company)
        profile.financial_year_end = date(timezone.localdate().year, 2, 28)
        profile.save()
        response = self.post('compliance-records/', {'rule_id': rule.pk, 'status': 'evidenced', 'evidence_id': source.pk, 'period_end': profile.financial_year_end.isoformat()})
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(self.check('za-cipc-annual-return')['finding'], 'evidence_recorded')
        source.status = 'rejected'
        source.save()
        self.assertEqual(self.check('za-cipc-annual-return')['finding'], 'action_required')

    def test_old_period_not_treated_as_current_filing_evidence(self):
        profile = self.profile(financial_year_end=date(2026, 2, 28))
        rule = ComplianceRule.objects.get(code='za-itr14')
        ComplianceRecord.objects.create(company=self.company, rule=rule, status='submitted', period_end=date(2025, 2, 28), updated_by=self.admin)
        self.assertFalse(self.check('za-itr14')['evidence_period_current'])

    def test_company_isolation_and_admin_write_permissions(self):
        self.profile(legal_name='Alpha name')
        BusinessProfile.objects.create(company=self.other_company, legal_name='Beta secret')
        self.assertNotIn('Beta secret', self.client.get(API + 'business-profile/').content.decode())
        self.client.force_login(self.manager)
        self.assertEqual(self.patch('business-profile/', {'legal_name': 'Forbidden'}).status_code, 403)
        self.assertEqual(self.post('turnover-declarations/', {}).status_code, 403)

    def test_compliance_agent_emits_official_rule_citations(self):
        self.profile(vat_registered=False)
        self.declaration('3000000')
        response = self.post('runs/', {'agent_id': self.agent.pk, 'question': 'Which compliance actions need attention?', 'request_key': str(uuid.uuid4())})
        self.assertEqual(response.status_code, 200, response.content)
        step = response.json()['result']['steps'][0]
        self.assertIn('R:za-vat-registration', step['completion']['citations'])
        self.assertIn('action_required', step['completion']['answer'])
        self.assertIn('checks', step['tools']['compliance'])
