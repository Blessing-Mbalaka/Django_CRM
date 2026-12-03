from django.db import migrations

RULES = [{'code': 'za-vat-registration', 'title': 'VAT registration screening', 'summary': 'SARS currently administers compulsory registration above R2.3 million of taxable supplies in a consecutive 12-month period from 1 April 2026. Specified expected supplies and contractual obligations also matter. Annual turnover alone does not establish taxable supplies. SARS notes the regulatory amendment is pending; specialist exceptions require review.', 'source_url': 'https://www.sars.gov.za/types-of-tax/value-added-tax/register-for-vat/', 'effective_from': '2026-04-01', 'parameters': {'threshold_zar': '2300000.00'}}, {'code': 'za-cipc-annual-return', 'title': 'CIPC annual return', 'summary': 'Companies and close corporations must track annual-return filing against their incorporation anniversary. Confirm the applicable filing window directly with CIPC. CIPC annual returns and SARS tax returns are separate obligations.', 'source_url': 'https://www.cipc.co.za/?page_id=4160', 'effective_from': '2024-07-01', 'parameters': {}}, {'code': 'za-beneficial-ownership', 'title': 'Beneficial ownership declaration', 'summary': 'CIPC requires relevant companies and close corporations to keep beneficial ownership records current and file with annual returns. New incorporations and changes have separate timing requirements. A filing receipt does not demonstrate ongoing accuracy.', 'source_url': 'https://www.cipc.co.za/?page_id=16055', 'effective_from': '2024-07-01', 'parameters': {}}, {'code': 'za-information-officer', 'title': 'POPIA information officer and privacy controls', 'summary': 'Organisations processing personal information must assess POPIA responsibilities and register the information officer before the officer performs statutory duties. Registration alone is not complete POPIA or PAIA compliance.', 'source_url': 'https://www.justice.gov.za/inforeg/', 'effective_from': '2021-07-01', 'parameters': {}}, {'code': 'za-uif', 'title': 'Employer UIF registration and contributions', 'summary': "UIF employer registration and monthly contributions require assessment when employees are not within statutory exclusions. SARS lists employment of less than 24 hours a month as an exclusion. Employee count alone does not establish every worker's eligibility.", 'source_url': 'https://www.sars.gov.za/types-of-tax/unemployment-insurance-fund/', 'effective_from': '2021-07-01', 'parameters': {}}, {'code': 'za-itr14', 'title': 'Company income tax return (ITR14)', 'summary': 'SARS states that a company ITR14 is due within 12 months after the financial year end. Entity-specific rules, exemptions and current filing notices should be checked with SARS.', 'source_url': 'https://www.sars.gov.za/faq/faq-when-must-the-itr14-return-be-submitted-to-sars/', 'effective_from': '2026-04-30', 'parameters': {}}]


def install_rules_and_agents(apps, schema_editor):
    Rule = apps.get_model('ai', 'ComplianceRule')
    Agent = apps.get_model('ai', 'Agent')
    Company = apps.get_model('companies', 'Company')
    for definition in RULES:
        values = dict(definition)
        code = values.pop('code')
        Rule.objects.update_or_create(code=code, defaults={**values, 'source_checked_on': '2026-11-24', 'review_due_on': '2027-02-22', 'version': 'ZA-2026-11-24', 'jurisdiction': 'ZA', 'enabled': True})
    for company_id in Company.objects.values_list('id', flat=True):
        Agent.objects.get_or_create(company_id=company_id, name='Compliance Advisor', defaults={'function': 'compliance', 'objective': 'Review declared company facts and official-source compliance screening. Explain missing evidence and propose actions for human review. Do not certify compliance.', 'tools': ['compliance', 'knowledge']})


class Migration(migrations.Migration):
    dependencies = [('ai', '0002_compliancerule_businessdatarevision_businessprofile_and_more')]
    operations = [migrations.RunPython(install_rules_and_agents, migrations.RunPython.noop)]
