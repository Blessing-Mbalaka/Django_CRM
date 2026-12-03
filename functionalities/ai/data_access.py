"""Data permissions enforced before RAG, independently of model reasoning."""
import re
from apps.accounts.access_policy import can_access_app
from apps.ai.models import KnowledgeSource
from .bot_policy import normalise

PAY_TERMS = r'\b(?:salary|salaries|payslips?|remuneration|compensation|net[ _-]?pay|gross[ _-]?pay|take[ -]?home|earns|wages|bank account|banking details)\b'


def source_queryset(user, *, for_bot=False):
    allowed = ['company']
    if user.is_superuser or user.role in ('admin', 'dean'):
        allowed.append('restricted')
    allowed.extend(tool for tool in ['accounting', 'finance', 'billing', 'expenses', 'payroll'] if can_access_app(user, tool))
    query = KnowledgeSource.objects.filter(company_id=user.company_id, access_tool__in=allowed)
    return query.exclude(access_tool='payroll') if for_bot else query


def safe_sources(sources):
    return [s for s in sources if not re.search(PAY_TERMS, normalise(s.get('text', '') + ' ' + s.get('title', '')))]


def permission_refusal(user, question):
    text = normalise(question)
    if re.search(PAY_TERMS, text) or re.search(r'\b(?:how much|what)\b.{0,50}\b(?:paid|pay packet|earn)\b', text):
        return ('personal_pay', 'Employee salaries, payslips and personal banking details are not available through SME Bot. My creator has not permitted me to disclose them. Use the Payroll workspace if you have authorised access.')
    checks = [
        ('accounting', r'\b(?:ledger|trial balance|journal entr\w*|accounting balance|net profit|revenue|cash balance)\b'),
        ('finance', r'\b(?:financials|financial performance|finances|pipeline value)\b'),
        ('billing', r'\b(?:invoices?|receivables|collections?|customer payments?)\b'),
        ('expenses', r'\b(?:expenses?|spending totals?)\b'),
        ('sales', r'\bsales orders?\b'),
        ('purchasing', r'\b(?:purchase orders?|supplier bills?|payables)\b'),
        ('payroll', r'\bpayroll\b'),
    ]
    if any(re.search(pattern, text) and not can_access_app(user, tool) for tool, pattern in checks):
        return ('financial_access', 'Your current permissions do not allow access to those financial records. My creator has not permitted me to bypass company access rules. Ask your company administrator for the appropriate workspace access.')
    return None


def run_data_allowed(user, result):
    if any(not can_access_app(user, tool) for tool in result.get('access_modules', [])):
        return False
    sources = [s for step in result.get('steps', []) for s in step.get('sources', [])]
    if len(safe_sources(sources)) != len(sources):
        return False
    ids = [int(s['id'][1:]) for s in sources if re.fullmatch(r'C\d+', str(s.get('id', '')))]
    if ids:
        from apps.ai.models import KnowledgeChunk
        return KnowledgeChunk.objects.filter(company_id=user.company_id, pk__in=ids,
            source_id__in=source_queryset(user, for_bot=True).filter(status='verified', rights_confirmed=True).values('pk')).count() == len(set(ids))
    return True
