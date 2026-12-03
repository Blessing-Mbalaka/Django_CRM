"""Transparent compliance screening, using declared facts and versioned official sources."""
from datetime import date
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from apps.ai.models import BusinessProfile, TurnoverDeclaration, BusinessDataRevision, ComplianceRule, ComplianceRecord
from .company_data import require_company

CHECKED = '2026-11-24'
RULES = [
    {'code': 'za-vat-registration', 'title': 'VAT registration screening',
     'summary': 'SARS currently administers compulsory registration above R2.3 million of taxable supplies in a consecutive 12-month period from 1 April 2026. Specified expected supplies and contractual obligations also matter. Annual turnover alone does not establish taxable supplies. SARS notes the regulatory amendment is pending; specialist exceptions require review.',
     'source_url': 'https://www.sars.gov.za/types-of-tax/value-added-tax/register-for-vat/', 'effective_from': '2026-04-01', 'parameters': {'threshold_zar': '2300000.00'}},
    {'code': 'za-cipc-annual-return', 'title': 'CIPC annual return',
     'summary': 'Companies and close corporations must track annual-return filing against their incorporation anniversary. Confirm the applicable filing window directly with CIPC. CIPC annual returns and SARS tax returns are separate obligations.',
     'source_url': 'https://www.cipc.co.za/?page_id=4160', 'effective_from': '2024-07-01', 'parameters': {}},
    {'code': 'za-beneficial-ownership', 'title': 'Beneficial ownership declaration',
     'summary': 'CIPC requires relevant companies and close corporations to keep beneficial ownership records current and file with annual returns. New incorporations and changes have separate timing requirements. A filing receipt does not demonstrate ongoing accuracy.',
     'source_url': 'https://www.cipc.co.za/?page_id=16055', 'effective_from': '2024-07-01', 'parameters': {}},
    {'code': 'za-information-officer', 'title': 'POPIA information officer and privacy controls',
     'summary': 'Organisations processing personal information must assess POPIA responsibilities and register the information officer before the officer performs statutory duties. Registration alone is not complete POPIA or PAIA compliance.',
     'source_url': 'https://www.justice.gov.za/inforeg/', 'effective_from': '2021-07-01', 'parameters': {}},
    {'code': 'za-uif', 'title': 'Employer UIF registration and contributions',
     'summary': 'UIF employer registration and monthly contributions require assessment when employees are not within statutory exclusions. SARS lists employment of less than 24 hours a month as an exclusion. Employee count alone does not establish every worker\'s eligibility.',
     'source_url': 'https://www.sars.gov.za/types-of-tax/unemployment-insurance-fund/', 'effective_from': '2021-07-01', 'parameters': {}},
    {'code': 'za-itr14', 'title': 'Company income tax return (ITR14)',
     'summary': 'SARS states that a company ITR14 is due within 12 months after the financial year end. Entity-specific rules, exemptions and current filing notices should be checked with SARS.',
     'source_url': 'https://www.sars.gov.za/faq/faq-when-must-the-itr14-return-be-submitted-to-sars/', 'effective_from': '2026-04-30', 'parameters': {}},
]


def public_values(instance, fields):
    return {field: None if getattr(instance, field) is None else str(getattr(instance, field)) if isinstance(getattr(instance, field), (date, Decimal)) else getattr(instance, field) for field in fields}


def record_revision(user, record, before, after):
    if before != after:
        BusinessDataRevision.objects.create(company_id=user.company_id, record_type=record._meta.model_name, record_id=record.pk,
            before=before, after=after, changed_by=user)


@transaction.atomic
def seed_rules():
    for definition in RULES:
        values = dict(definition)
        code = values.pop('code')
        ComplianceRule.objects.update_or_create(code=code, defaults={**values, 'source_checked_on': CHECKED, 'review_due_on': '2027-02-22', 'version': 'ZA-2026-11-24', 'jurisdiction': 'ZA', 'enabled': True})


def applicability(rule, profile, declaration, today):
    if not profile or profile.country != rule.jurisdiction:
        return None, 'Add the company profile and jurisdiction; this catalogue currently covers South Africa only.'
    if today > rule.review_due_on:
        return None, 'The source review date has expired. Recheck the official source before relying on this rule.'
    if today < rule.effective_from:
        return None, 'This rule version is not effective for the assessment date.'
    if rule.code == 'za-vat-registration':
        if profile.vat_registered is True:
            return True, 'VAT registration is declared; review ongoing filing obligations separately.'
        if not declaration or declaration.currency != 'ZAR':
            return None, 'Add a ZAR declaration of taxable supplies over a consecutive 12-month period; turnover is not substituted.'
        if (today - declaration.period_end).days > 90:
            return None, 'Taxable-supplies evidence is more than 90 days old. Refresh the screening data.'
        actual, expected = declaration.taxable_supplies_12m, declaration.expected_taxable_supplies_12m
        threshold = Decimal(rule.parameters['threshold_zar'])
        if (actual is not None and actual > threshold) or (expected is not None and expected > threshold):
            return True, 'Declared actual or expected 12-month taxable supplies exceed the configured SARS threshold; obtain registration advice promptly.'
        if actual is None or expected is None:
            return None, 'Actual and expected taxable supplies are both needed for below-threshold screening.'
        return False, 'Declared actual and expected supplies do not exceed the threshold. This does not cancel an existing registration or resolve special cases.'
    if rule.code in ('za-cipc-annual-return', 'za-beneficial-ownership', 'za-itr14'):
        if profile.entity_type in ('private_company', 'close_corporation'):
            return True, 'Declared entity type is in this screening rule. Verify the applicable filing and reporting period.'
        if profile.entity_type in ('sole_trader', 'partnership'):
            return False, 'This company/close-corporation screening rule does not apply to the declared entity type; other obligations may apply.'
        return None, 'Confirm the entity-specific position; this simplified screen does not classify this entity type.'
    if rule.code == 'za-information-officer':
        return profile.processes_personal_data, 'Applicability uses the declared processing of personal information; assess exemptions and all privacy controls separately.'
    if rule.code == 'za-uif':
        if profile.employee_count == 0:
            return False, 'No employees are declared; reassess when employment changes.'
        if profile.employees_24h_month is True:
            return True, 'Employees working at least 24 hours per month are declared; check statutory exclusions and registration.'
        return None, 'Confirm employment hours and exclusions. Employee count alone cannot determine UIF liability.'
    return None, 'Manual specialist review is required.'


def compliance_snapshot(user, company_id):
    require_company(user, company_id)
    today = timezone.localdate()
    profile = BusinessProfile.objects.filter(company_id=company_id).first()
    declaration = TurnoverDeclaration.objects.filter(company_id=company_id, period_end__lte=today).order_by('-period_end', '-updated_at').first()
    records = {record.rule_id: record for record in ComplianceRecord.objects.filter(company_id=company_id).select_related('evidence')}
    missing = []
    if not profile:
        missing.append('company profile and entity type')
    else:
        fields = [('incorporation_date', 'incorporation date'), ('financial_year_end', 'most recent completed financial year end'),
            ('employee_count', 'employee count'), ('processes_personal_data', 'whether the company processes personal information'), ('vat_registered', 'VAT registration status')]
        if profile.entity_type == 'unknown':
            missing.append('entity type')
        for field, label in fields:
            if getattr(profile, field) is None:
                missing.append(label)
        if profile.employee_count and profile.employees_24h_month is None:
            missing.append('whether employees work at least 24 hours per month')
    if not declaration:
        missing.append('annual turnover declaration and reporting period')
    if not profile or profile.vat_registered is not True:
        if not declaration or declaration.taxable_supplies_12m is None:
            missing.append('actual taxable supplies over 12 months')
        if not declaration or declaration.expected_taxable_supplies_12m is None:
            missing.append('expected taxable supplies over 12 months')
    checks = []
    for rule in ComplianceRule.objects.filter(enabled=True):
        applies, reason = applicability(rule, profile, declaration, today)
        record = records.get(rule.pk)
        evidence_valid = bool(record and record.evidence and record.evidence.company_id == company_id and record.evidence.status == 'verified' and record.evidence.rights_confirmed)
        period_current = not (record and rule.code in ('za-cipc-annual-return', 'za-beneficial-ownership', 'za-itr14') and (not record.period_end or not profile or not profile.financial_year_end or record.period_end < profile.financial_year_end))
        if applies is None:
            finding = 'needs_information'
        elif not applies:
            finding = 'not_triggered_by_declared_data'
        elif record and record.status == 'evidenced' and evidence_valid and period_current and (record.due_date is None or record.due_date >= today):
            finding = 'evidence_recorded'
        else:
            finding = 'action_required'
        checks.append({'id': f'R:{rule.code}', 'rule_id': rule.pk, 'code': rule.code, 'title': rule.title, 'applicable': applies, 'finding': finding,
            'reason': reason, 'summary': rule.summary, 'official_source': rule.source_url, 'version': rule.version, 'source_checked_on': rule.source_checked_on.isoformat(),
            'review_due_on': rule.review_due_on.isoformat(), 'tracking_status': record.status if record else 'open',
            'due_date': record.due_date.isoformat() if record and record.due_date else None, 'period_end': record.period_end.isoformat() if record and record.period_end else None,
            'record_present': record is not None,
            'evidence_reviewed': evidence_valid, 'evidence_period_current': bool(record and period_current)})
    return {'company_id': company_id, 'assessed_on': today.isoformat(), 'profile_updated_at': profile.updated_at.isoformat() if profile else None,
        'company_details': {**public_values(profile, ['legal_name', 'registration_number', 'entity_type', 'country', 'incorporation_date', 'financial_year_end', 'employee_count', 'employees_24h_month', 'processes_personal_data', 'vat_registered', 'business_description']),
            'entity_type_label': profile.get_entity_type_display()} if profile else None,
        'declared_financials': public_values(declaration, ['id', 'period_start', 'period_end', 'annual_turnover', 'currency', 'taxable_supplies_12m', 'expected_taxable_supplies_12m']) if declaration else None,
        'basis': 'Owner-declared business facts and evidence. Declared turnover is not substituted for ledger revenue or VAT taxable supplies.',
        'missing_details': missing, 'details_url': '/ai/studio/business/', 'checks': checks, 'limitations': 'Screening and evidence tracking only; not certification or a complete legal audit. Sector licences, PAYE, SDL, COIDA, B-BBEE, ISO and other obligations need separate assessment. No filings are submitted automatically.'}
