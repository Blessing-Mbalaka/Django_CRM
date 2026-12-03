from django.test import SimpleTestCase
from functionalities.ai.response_presentation import presentation


class ResponsePresentationTests(SimpleTestCase):
    def test_compliance_repair_is_a_response_with_actions_and_evidence(self):
        result = presentation({'tools': {'compliance': {'checks': [{'id':'R:1','title':'Example obligation','finding':'action_required','reason':'Example needs follow-up.','official_source':'https://example.org/rule'}]}}, 'sources': []})
        self.assertIn('1 compliance item whose filing or supporting evidence still needs confirmation',result['answer'])
        self.assertNotIn('Local evidence report',result['answer'])
        self.assertEqual(result['response_mode'],'assembled_from_findings')
        self.assertEqual(result['evidence_rows'][0]['reference'],'R:1')
        self.assertTrue(result['recommendations'])

    def test_missing_financials_are_unknown_and_decimal_strings_are_preserved(self):
        result = presentation({'tools': {'financial': {'ledger_currency':'ZAR','periods':[{'period':'2026-11-01','revenue':None,'net_profit':'123.45'}], 'billing_by_currency':{'ZAR':{'outstanding':'67.89'}}}}, 'sources': []})
        self.assertEqual(result['evidence_rows'][0]['finding'],'Unknown')
        self.assertEqual(result['evidence_rows'][1]['finding'],'123.45 ZAR')
        self.assertEqual(result['evidence_rows'][2]['finding'],'67.89 ZAR')

    def test_human_advice_names_the_record_and_does_not_assume_a_missed_filing(self):
        checks=[{'id':'R:za-itr14','code':'za-itr14','title':'Company income tax return','finding':'action_required','reason':'Declared entity type applies.','due_date':None}]
        result=presentation({'tools':{'compliance':{'checks':checks}},'sources':[]})
        self.assertIn('Check your SARS records',result['answer'])
        self.assertIn('submission confirmation',result['answer'])
        self.assertIn('may already have completed',result['answer'])
        self.assertIn('cannot tell you which is most urgent',result['answer'])
        self.assertEqual(result['evidence_rows'][0]['finding'],'Not confirmed in the app')

    def test_successful_compliance_explanation_is_not_replaced_with_checklist(self):
        checks=[{'id':'R:za-itr14','title':'Company tax return','finding':'action_required','reason':'Entity type applies.'}]
        result=presentation({'tools':{'compliance':{'checks':checks}},'sources':[]},draft='Check the submission receipt for your company tax return.')
        self.assertEqual(result['answer'],'Check the submission receipt for your company tax return.')
        self.assertEqual(result['response_mode'],'model_with_findings')
        self.assertEqual(result['evidence_rows'][0]['reference'],'R:za-itr14')

    def test_existing_profile_and_zero_values_are_not_described_as_missing(self):
        compliance = {'company_details': {'legal_name':'Saved Business', 'entity_type_label':'Private company', 'employee_count':0, 'vat_registered':False},
            'missing_details': [], 'declared_financials': {'annual_turnover':'0.00','currency':'ZAR','period_start':'2025-11-01','period_end':'2026-11-01'},
            'checks':[{'id':'R:za-itr14','title':'Company tax return','finding':'action_required','reason':'Entity type applies.', 'record_present':False}]}
        result = presentation({'tools':{'compliance':compliance},'sources':[]})
        self.assertIn('Business: Saved Business',result['answer'])
        self.assertIn('employees: 0',result['answer'])
        self.assertIn('ZAR 0.00',result['answer'])
        self.assertIn('You do not need to enter them again',result['answer'])
        self.assertIn('No compliance tracking entry',result['evidence_rows'][0]['detail'])
