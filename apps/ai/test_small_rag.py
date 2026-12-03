import json
from unittest.mock import patch
from django.test import SimpleTestCase
from functionalities.ai.small_rag import complete
from functionalities.ai.embeddings import embed, SMALL_MODEL
from functionalities.ai.small_rag import guard_missing_facts
from functionalities.ai.small_rag import is_context_echo


class SmallRagTests(SimpleTestCase):
    def test_context_dump_is_rejected_but_brief_supporting_quote_is_allowed(self):
        self.assertTrue(is_context_echo('Evidence: Known company context: {"management_style": "owner led", "cash_position": "tight"}', ''))
        text=' '.join('The owner directly supervises deliveries and approves purchases for the business.' for _ in range(8))
        self.assertTrue(is_context_echo(text,text))
        self.assertFalse(is_context_echo('Review cash timing before expanding. The owner still approves purchases, so discuss delegation.',text))

    @patch('functionalities.ai.ollama.call',side_effect=[{'message':{'content':'Evidence: Company facts: copied profile'}}, {'message':{'content':'Review overdue invoices weekly and agree a clear payment follow-up routine.'}}])
    def test_echo_gets_one_fresh_generation_and_only_advice_is_displayed(self,call):
        output=complete(self.context)
        self.assertEqual(call.call_count,2)
        self.assertEqual(output['provider'],'ollama_tinyllama_rag')
        self.assertEqual(output['metrics']['echo_retries'],1)
        self.assertNotIn('copied profile',output['answer'])

    @patch('functionalities.ai.ollama.call',return_value={'message':{'content':'Evidence: Company facts: copied profile'}})
    def test_repeated_echo_fails_clearly_without_a_substitute_answer(self,call):
        output=complete(self.context)
        self.assertEqual(call.call_count,2)
        self.assertEqual(output['response_mode'],'evidence_only')
        self.assertIn('copied the supplied context',output['fallback_reason'])
        self.assertNotIn('copied profile',output['answer'])

    def test_unknown_fact_is_not_nonexistence(self):
        answer, guarded = guard_missing_facts('The company does not have a VAT registration date.', 'No VAT registration date is supplied.')
        self.assertTrue(guarded)
        self.assertIn('does not confirm', answer)

    def test_explicit_negative_evidence_is_preserved(self):
        answer, guarded = guard_missing_facts('The company is not registered.', 'The company is not registered.')
        self.assertFalse(guarded)
        self.assertEqual(answer, 'The company is not registered.')

    def test_unsupplied_date_qualifier_is_removed(self):
        answer, guarded = guard_missing_facts('The company is not registered for the specified date.', 'The company is not VAT registered.')
        self.assertTrue(guarded)
        self.assertEqual(answer, 'The company is not registered.')

    def test_explicit_vat_negative_cannot_be_reversed(self):
        answer, guarded = guard_missing_facts('Yes, the company is VAT registered.', 'The company is not VAT registered.')
        self.assertTrue(guarded)
        self.assertIn('not VAT registered',answer)

    def setUp(self):
        self.context = {'question': 'How should invoices be collected?', 'tools': {}, 'sources': [
            {'id': 'C1', 'title': 'Verified collection guide', 'locator': 'page 1', 'text': 'Review overdue invoices weekly.'}]}

    @patch('functionalities.ai.ollama.call', return_value={'message': {'content': 'Review overdue invoices weekly.'}})
    def test_plain_rag_needs_no_tools_or_json(self, call):
        output = complete(self.context, 'Primary provider unavailable')
        self.assertEqual(output['provider'], 'ollama_tinyllama_rag')
        self.assertEqual(output['citations'], ['C1'])
        payload = call.call_args.args[1]
        self.assertNotIn('tools', payload)
        self.assertNotIn('format', payload)
        self.assertEqual(payload['options']['num_ctx'], 2048)
        self.assertEqual(payload['options']['num_predict'], -1)
        self.assertEqual(payload['keep_alive'], '0s')

    @patch('functionalities.ai.ollama.call', return_value={'message': {'content': 'Review overdue invoices weekly.'}})
    def test_actual_check_stage_is_emitted_before_check_result(self, call):
        from unittest.mock import Mock
        checking = Mock()
        output = complete(self.context,on_check=checking)
        checking.assert_called_once()
        self.assertEqual(output['evidence_check']['status'],'checked')
        self.assertIn('do not verify every claim',output['evidence_check']['message'])

    @patch('functionalities.ai.ollama.call', side_effect=ValueError('Insufficient memory'))
    def test_unavailable_model_returns_evidence(self, call):
        output = complete(self.context)
        self.assertEqual(output['provider'], 'extractive_rag')
        self.assertIn('Review overdue invoices weekly', json.dumps(output['evidence_rows']))
        self.assertIn('AI generation failed', output['limitation'])
        self.assertIn('AI could not finish', output['answer'])
        self.assertEqual(output['response_mode'],'evidence_only')
        self.assertNotIn('I found relevant passages',output['answer'])

    @patch('functionalities.ai.ollama.call', return_value={'message': {'content': '<tool_call>lookup</tool_call>'}})
    def test_tool_like_output_returns_evidence(self, call):
        self.assertEqual(complete(self.context)['provider'], 'extractive_rag')

    @patch('functionalities.ai.embeddings.encoder', side_effect=MemoryError())
    def test_embedding_oom_is_a_recoverable_error(self, encoder):
        with self.assertRaisesRegex(ValueError, 'text retrieval remains available'):
            embed(SMALL_MODEL, ['Invoice collection'])

    @patch('functionalities.ai.ollama.call', return_value={'message': {'content': 'Review overdue invoices weekly.'}})
    def test_company_variables_are_rendered_without_model_rewriting(self, call):
        self.context['tools'] = {'operations': {'completed_orders': 12345}}
        output = complete(self.context)
        self.assertIn('12345', json.dumps(output['evidence_rows']))
        self.assertNotIn('12345', str(call.call_args.args[1]['messages']))

    @patch('functionalities.ai.ollama.call')
    def test_no_uploads_still_returns_calculated_data_without_model(self, call):
        output = complete({'question': 'Review business activity', 'sources': [], 'tools': {'operations': {'completed_orders': 12}}})
        self.assertEqual(output['provider'], 'extractive_rag')
        self.assertIn('12', json.dumps(output['evidence_rows']))
        call.assert_not_called()

    @patch('functionalities.ai.ollama.call', return_value={'done_reason':'length','eval_count':96,'message':{'content':'Friday following the Friday following the ' * 12}})
    def test_repetition_or_truncation_returns_explicit_failure_and_attempt_metrics(self, call):
        output = complete(self.context)
        self.assertEqual(output['provider'],'extractive_rag')
        self.assertIn('could not finish',output['fallback_reason'])
        self.assertEqual(output['metrics']['output_tokens'],96)
        self.assertEqual(output['response_mode'],'evidence_only')

    @patch('functionalities.ai.ollama.call', return_value={'done_reason':'stop','eval_count':180,'message':{'content':'Review the linked filing confirmations and check their reporting periods.'}})
    def test_finished_explanation_over_old_limit_is_kept_for_compliance(self, call):
        self.context['sources']=[]
        self.context['tools']={'compliance': {'basis':'Declared company facts.', 'limitations':'Screening only.', 'company_details':{'legal_name':'Saved Business','employee_count':8}, 'missing_details':[],
            'checks':[{'id':'R:za-itr14','title':'Company tax return','finding':'action_required','reason':'Entity type applies.', 'official_source':'https://www.sars.gov.za/'}]}}
        output=complete(self.context)
        self.assertEqual(output['provider'],'ollama_tinyllama_rag')
        self.assertEqual(output['answer'],'Review the linked filing confirmations and check their reporting periods.')
        self.assertEqual(output['response_mode'],'model_with_findings')
        self.assertIn('Saved Business',str(call.call_args.args[1]['messages']))
        self.assertEqual(output['metrics']['output_tokens'],180)

    def test_observed_instruction_echo_and_unsupported_filing_claims_are_not_answers(self):
        self.context['tools']={'compliance': {'basis':'Declared facts.', 'limitations':'Screening only.', 'missing_details':[], 'checks':[]}}
        for draft in ['Please provide three short paragraphs with practical advice.',
            'The app should be able to generate these filing receipts.',
            'Please ensure that all required company profile fields have been filled in.']:
            with self.subTest(draft=draft), patch('functionalities.ai.ollama.call',return_value={'message':{'content':draft}}):
                output=complete(self.context)
                self.assertEqual(output['response_mode'],'evidence_only')
                self.assertNotIn(draft,output['answer'])
                self.assertIn('AI could not finish',output['answer'])
