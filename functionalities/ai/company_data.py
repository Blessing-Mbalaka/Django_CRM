"""Read live host records. Never copy financial entries into an AI ledger."""
from calendar import monthrange
from datetime import date
from decimal import Decimal
from collections import defaultdict

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db.models import Sum
from django.utils import timezone
from apps.accounts.access_policy import can_access_app
from apps.companies.tenancy import company_context

ZERO = Decimal('0')


def require_company(user, company_id):
    if not user.is_authenticated or not user.is_active or user.company_id != company_id or not user.company.is_active or not user.has_verified_access:
        raise PermissionDenied('An active, verified company identity is required.')


def month_start(offset, today):
    number = today.year * 12 + today.month - 1 + offset
    year, month = divmod(number, 12)
    return date(year, month + 1, 1)


def amount(value):
    return str(value.quantize(Decimal('0.01'))) if value is not None else None


def financial_snapshot(user, company_id):
    require_company(user, company_id)
    from apps.accounting.models import JournalLine
    from apps.billing.models import Invoice
    from apps.expenses.models import Expense
    from apps.finance.models import FinancialRecord
    today = timezone.localdate()
    payload = {'company_id': company_id, 'as_of': today.isoformat(), 'ledger_currency': getattr(settings, 'SME_LEDGER_CURRENCY', 'ZAR'),
               'basis': 'Accrual ledger; posted and reversed journals including reversal entries. Invoices, payments and expenses below are separate operational views, never added to ledger revenue.',
               'periods': [], 'warnings': [], 'provenance': []}
    with company_context(company_id):
        if can_access_app(user, 'accounting'):
            for offset in range(-6, 1):
                start = month_start(offset, today)
                end = min(today, date(start.year, start.month, monthrange(start.year, start.month)[1]))
                lines = JournalLine.objects.filter(company_id=company_id, entry__company_id=company_id, account__company_id=company_id, entry__status__in=['posted', 'reversed'], entry__date__lte=end)
                activity = lines.filter(entry__date__gte=start)
                flows = defaultdict(zero_amount)
                for row in activity.values('account__account_type', 'account__system_role').annotate(debit=Sum('debit'), credit=Sum('credit')):
                    kind = row['account__account_type']
                    if kind == 'revenue':
                        flows['revenue'] += row['credit'] - row['debit']
                    if kind == 'expense':
                        flows['expenses'] += row['debit'] - row['credit']
                    if row['account__system_role'] == 'cost_of_goods_sold':
                        flows['cogs'] += row['debit'] - row['credit']
                balances = defaultdict(zero_amount)
                for row in lines.values('account__system_role').annotate(debit=Sum('debit'), credit=Sum('credit')):
                    balances[row['account__system_role']] += row['debit'] - row['credit']
                observed = activity.exists()
                payload['periods'].append({'period': start.isoformat(), 'through': end.isoformat(), 'complete_month': end.day == monthrange(end.year, end.month)[1],
                    'revenue': amount(flows['revenue']) if observed else None,
                    'net_profit': amount(flows['revenue'] - flows['expenses']) if observed else None,
                    'cogs': amount(flows['cogs']) if observed else None,
                    'operating_expenses': amount(flows['expenses'] - flows['cogs']) if observed else None,
                    'cash': amount(balances['bank']) if lines.filter(account__system_role='bank').exists() else None,
                    'receivables': amount(balances['accounts_receivable']) if lines.filter(account__system_role='accounts_receivable').exists() else None,
                    'payables': amount(-balances['accounts_payable']) if lines.filter(account__system_role='accounts_payable').exists() else None,
                    'inventory': amount(balances['inventory']) if lines.filter(account__system_role='inventory').exists() else None,
                    'current_assets': None, 'current_liabilities': None, 'operating_cash_flow': None})
            payload['provenance'].append({'model': 'accounting.JournalLine', 'status': ['posted', 'reversed'], 'scope': company_id})
            payload['warnings'].append('Current/noncurrent classification and operating cash-flow classification are unavailable; liquidity and operating-cash-flow ratios remain unknown. Months with no postings are unknown, not confirmed zero.')
        else:
            payload['warnings'].append('Accounting permission is required for ledger financials.')
        if can_access_app(user, 'billing'):
            totals = {}
            invoices = Invoice.objects.filter(company_id=company_id).exclude(status__in=['draft', 'void']).prefetch_related('lines', 'payments')
            for invoice in invoices:
                group = totals.setdefault(invoice.currency, {'invoiced': ZERO, 'payments': ZERO, 'outstanding': ZERO, 'overdue': ZERO, 'invoice_count': 0})
                paid = sum((p.amount for p in invoice.payments.all() if p.company_id == company_id), ZERO)
                balance = max(invoice.total - paid, ZERO)
                group['invoiced'] += invoice.total
                group['payments'] += paid
                group['outstanding'] += balance
                group['overdue'] += balance if invoice.due_date < today else ZERO
                group['invoice_count'] += 1
            payload['billing_by_currency'] = {currency: {key: amount(value) if isinstance(value, Decimal) else value for key, value in values.items()} for currency, values in totals.items()}
            payload['provenance'].append({'model': 'billing.Invoice / InvoiceLine / Payment', 'scope': company_id, 'basis': 'Lifetime issued invoices, grouped by currency; not ledger income'})
        if can_access_app(user, 'expenses'):
            payload['expense_register'] = [{'status': row['status'], 'amount': amount(row['total'])} for row in Expense.objects.filter(company_id=company_id).values('status').annotate(total=Sum('amount'))]
            payload['warnings'].append('Expense register amounts have no currency column in the host schema; shown separately without currency conversion.')
        if can_access_app(user, 'finance'):
            pipeline = FinancialRecord.objects.filter(company_id=company_id, record_type='pipeline').aggregate(total=Sum('amount'))['total']
            payload['estimated_pipeline'] = amount(pipeline)  # Never treated as recognised revenue.
    return payload


def zero_amount():
    """Named Decimal factory for financial aggregation."""
    return ZERO


def operational_snapshot(user, company_id):
    require_company(user, company_id)
    from apps.tasks.models import Task, Project
    from apps.sales.models import SalesOrder
    from apps.purchasing.models import PurchaseOrder
    from django.db.models import Count
    result = {'company_id': company_id, 'observed_at': timezone.now().isoformat(), 'limitations': 'Activity counts describe recorded work; verified procedure documents are needed to establish how the company operates.'}
    with company_context(company_id):
        if can_access_app(user, 'tasks'):
            result['tasks'] = {'total': Task.objects.filter(company_id=company_id).count(), 'completed': Task.objects.filter(company_id=company_id, completed_at__isnull=False).count()}
            result['projects'] = list(Project.objects.filter(company_id=company_id).values('status').annotate(count=Count('pk')))
        for tool, model in [('sales', SalesOrder), ('purchasing', PurchaseOrder)]:
            if can_access_app(user, tool):
                result[tool] = list(model.objects.filter(company_id=company_id).values('status').annotate(count=Count('pk')))
    return result
