"""Readable responses assembled from scoped application findings and source text."""
import json

COMPLIANCE_ADVICE = {
    'za-beneficial-ownership': ('Company ownership records', 'Check your latest CIPC beneficial-ownership filing: the record of who ultimately owns or controls the company. Add the filing confirmation and make sure the ownership details are still correct.'),
    'za-cipc-annual-return': ('CIPC annual return', 'Check whether the CIPC annual return for the relevant company anniversary has been filed. Add the confirmation and the year it covers. This is separate from your SARS tax return.'),
    'za-information-officer': ('Personal information and privacy', 'Confirm who is responsible for personal information in your business. Check the information-officer registration and record the privacy controls you actually use, such as access restrictions and handling customer information.'),
    'za-itr14': ('Company tax return', 'Check your SARS records to see whether the company income tax return was submitted for the completed financial year. Add the submission confirmation and the financial year it covers.'),
    'za-uif': ('Employee UIF records', 'Check your employer UIF registration and contribution records for the employees covered by this check. Add the registration reference and recent contribution records, and confirm which employees are covered.'),
    'za-vat-registration': ('VAT registration', 'Check your actual VAT registration status with SARS. The turnover or taxable-supplies screening here does not establish whether you are already registered.'),
}


def presentation(context, draft=''):
    rows, paragraphs, recommendations = [], [], []
    compliance = context['tools'].get('compliance', {})
    checks = compliance.get('checks', [])
    if checks:
        details = compliance.get('company_details') or {}
        if details:
            facts = []
            for field, label in [('legal_name', 'Business'), ('entity_type_label', 'entity type'), ('employee_count', 'employees'), ('financial_year_end', 'financial year end')]:
                if details.get(field) is not None and details[field] != '':
                    facts.append(f'{label}: {details[field]}')
            if details.get('vat_registered') is not None:
                facts.append('declared VAT status: ' + ('registered' if details['vat_registered'] else 'not registered'))
            declared = compliance.get('declared_financials') or {}
            if declared.get('annual_turnover') is not None:
                facts.append(f"declared annual turnover: {declared['currency']} {declared['annual_turnover']} (period {declared['period_start']} to {declared['period_end']})")
            paragraphs.append('I found and used your saved company details. ' + '; '.join(facts) + '.')
            if not compliance.get('missing_details'):
                paragraphs.append('All company fields required by this screening are filled in. You do not need to enter them again.')
        attention = [item for item in checks if item['finding'] == 'action_required']
        unknown = [item for item in checks if item['finding'] == 'needs_information']
        if attention:
            item_label = 'item' if len(attention) == 1 else 'items'
            paragraphs.append(f"There are {len(attention)} compliance {item_label} whose filing or supporting evidence still needs confirmation. These flags concern evidence of completion, not missing company profile details. You may already have completed them. Here is what to check and record in Company & Compliance.")
        elif unknown:
            paragraphs.append('I need a few more business details before I can assess these items. Fill in the missing information listed below, then run the check again.')
        else:
            paragraphs.append('The app has recorded evidence or found no trigger for the items below. Check that the records cover the correct period and still match your business.')
        checklist = []
        for check in checks:
            finding = check['finding']
            code = check.get('code',check['id'].removeprefix('R:'))
            title, advice = COMPLIANCE_ADVICE.get(code,(check['title'],'Check whether this item has been completed and add a record showing the period it covers.'))
            if finding == 'action_required':
                action = advice
                detail = ('No compliance tracking entry has been saved for this item.' if check.get('record_present') is False else 'A current, reviewed supporting record has not been confirmed for this item.') + ' Your company details were used to assess whether it applies; this flag does not prove it has not been done.'
                checklist.append(title + ': ' + advice)
            elif finding == 'needs_information':
                action = 'Update the relevant company details or reporting figures, then check again. ' + check['reason']
                detail = 'There is not enough current information to decide whether this applies.'
            elif finding == 'evidence_recorded':
                action = 'Open the linked record and confirm it covers the correct period and remains accurate.'
                detail = 'Evidence is recorded in the app; that is not proof of full legal compliance.'
            else:
                action = advice if code == 'za-vat-registration' else 'Check again if your company details or circumstances change.'
                detail = check['reason']
            labels = {'action_required':'Not confirmed in the app','needs_information':'Details needed','evidence_recorded':'Evidence recorded','not_triggered_by_declared_data':'Not triggered by your declared details'}
            rows.append({'area': title, 'finding': labels.get(finding,finding.replace('_',' ')), 'detail': detail,
                'action': action, 'reference': check['id'], 'url': check.get('official_source', ''), 'basis': 'Built-in screening rule'})
            if finding in ('action_required', 'needs_information'):
                recommendations.append({'text': check['title'] + ': ' + action, 'citations': [check['id']]})
        if checklist:
            paragraphs.append('\n\n'.join(f'{index}. {item}' for index,item in enumerate(checklist,1)))
        if attention and any(not item.get('due_date') for item in attention):
            paragraphs.append('I do not have confirmed due dates for all of these items, so I cannot tell you which is most urgent. Check the dates in your CIPC, SARS or employer records and add them to Company & Compliance.')
        if any(item['finding']=='not_triggered_by_declared_data' and item.get('code',item['id'].removeprefix('R:'))=='za-vat-registration' for item in checks):
            paragraphs.append('VAT: this screening did not raise a new registration flag. Check your actual VAT status with SARS; this result does not mean you are unregistered or remove obligations attached to an existing registration.')
    financial = context['tools'].get('financial', {})
    if financial:
        periods = financial.get('periods', [])
        if periods:
            latest = periods[-1]
            for field, label in [('revenue', 'Ledger revenue'), ('net_profit', 'Ledger net profit')]:
                value = latest.get(field)
                rows.append({'area': label, 'finding': 'Unknown' if value is None else str(value) + ' ' + financial.get('ledger_currency', ''),
                    'detail': 'Ledger period starting ' + str(latest.get('period', 'unknown')), 'action': 'Review against reconciled ledger records.',
                    'reference': 'T:financial', 'url': '', 'basis': 'Application-calculated data'})
        paragraphs.append('The financial figures below come directly from the application. Missing values remain unknown; they are not treated as zero.')
        for currency, balances in financial.get('billing_by_currency', {}).items():
            for key, label in [('outstanding', 'Outstanding invoices'), ('overdue', 'Overdue invoices')]:
                if key in balances:
                    rows.append({'area': label, 'finding': str(balances[key]) + ' ' + currency,
                        'detail': 'Calculated invoice balances; separate from ledger revenue.', 'action': 'Reconcile customer payments before following up.',
                        'reference': 'T:financial', 'url': '', 'basis': 'Application-calculated data'})
    maturity = context['tools'].get('maturity')
    if maturity:
        paragraphs.append('This advisor uses Churchill and Lewis (1983) as a descriptive framework. Your proposed stage is ' + maturity.get('proposed_stage_label','Not selected') + '. It is an owner hypothesis, not a calculated result. Ask the AI to compare the saved facts with the authors’ descriptions.')
        from .intelligence.maturity import FACTORS
        for key,label in FACTORS.items():
            value = maturity.get('profile',{}).get(key,'')
            rows.append({'area':label,'finding':'Owner-declared' if value else 'Not described','detail':value or 'No company narrative has been saved for this area.',
                'action':'Review the description and supporting records.' if value else 'Describe this area on the Maturity Advisor page.',
                'reference':'T:maturity','url':maturity.get('source_url',''),'basis':'Qualitative company profile; no numerical scoring'})
    for name in ('operations', 'forecast'):
        values = context['tools'].get(name)
        if values:
            paragraphs.append('Review the recorded ' + name + ' findings below alongside the supporting company records.')
            for key, value in list(values.items())[:8]:
                rows.append({'area': name.title() + ': ' + key.replace('_', ' '), 'finding': 'Unknown' if value is None else str(value) if isinstance(value, (str, int, float, bool)) else json.dumps(value, default=str),
                    'detail': 'Recorded application output; review its scope and limitations.', 'action': 'Confirm the underlying records before acting.',
                    'reference': 'T:' + name, 'url': '', 'basis': 'Application-calculated or recorded data'})
    for source in context['sources'][:5]:
        rows.append({'area': source['title'], 'finding': 'Relevant source excerpt', 'detail': source['text'][:900],
            'action': 'Review this passage in its original context before applying it.', 'reference': source['id'],
            'url': source.get('url', ''), 'download_url': source.get('download_url',''), 'basis': source.get('locator', 'Selected source')})
    if not paragraphs and context['sources']:
        paragraphs.append('I found relevant passages for your question. Use the evidence table to review what the sources actually say and identify what applies to your business. Facts not supplied by these passages remain unconfirmed.')
    if not paragraphs:
        paragraphs.append('I cannot confirm an answer from the information currently available. Add or verify relevant company details and documents, then ask again.')
    if draft:
        # Keep the model's explanation visible; the table preserves exact findings.
        paragraphs = [draft]
    uncertainty = 'I can explain the available findings, but I cannot confirm missing facts or unsupported conclusions. Review the supporting information before acting.'
    if not draft and not checks:
        paragraphs.append(uncertainty)
    return {'answer': '\n\n'.join(paragraphs), 'evidence_rows': rows, 'uncertainty_note':uncertainty,
        'response_mode': 'model_with_findings' if draft else 'assembled_from_findings', 'recommendations': recommendations}
