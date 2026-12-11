"""One role policy for financial pages, APIs and navigation."""
from rest_framework.permissions import BasePermission


# These workspaces expose prices, costs, valuations, bank data or financial totals.
FINANCIAL_APPS = frozenset({'accounting', 'finance', 'billing', 'analytics', 'ai',
                            'purchasing', 'sales', 'products', 'inventory', 'alerts', 'centres', 'expenses'})

TOOLS = {
    'bot': 'SME conversation bot',
    'find_smes': 'Networking',
    'marketing': 'Marketing', 'tasks': 'Project Management', 'clients': 'CRM / Customers',
    'engagements': 'Engagements', 'documents': 'Documents', 'communication': 'Communication',
    'expenses': 'Expenses', 'accounting': 'Accounting', 'finance': 'Financial Overview',
    'billing': 'Invoicing', 'inventory': 'Inventory', 'products': 'Products and Services',
    'purchasing': 'Purchasing', 'sales': 'Sales', 'analytics': 'Reports and Analytics',
    'ai': 'AI Insights', 'alerts': 'Alerts', 'centres': 'Departments', 'payroll': 'Payroll (separate permission)',
}


def default_tool_level(user, tool):
    executive = user.is_superuser or user.role in ('admin', 'dean')
    manager = executive or user.role == 'director'
    if tool == 'payroll':
        return 'manage' if executive else 'none'
    if tool == 'centres' and manager and not executive:
        return 'view'
    if tool in FINANCIAL_APPS:
        return 'manage' if manager else 'none'
    if tool in ('tasks', 'documents'):
        return 'manage'
    return 'manage' if manager or (user.role == 'lead' and tool in ('clients', 'engagements', 'communication')) else 'view'


def company_tool_level(user, tool):
    from .models import CompanyToolAccess
    if user.is_superuser:
        return 'manage'
    return CompanyToolAccess.objects.filter(company_id=user.company_id, tool=tool).values_list('level', flat=True).first() or 'manage'


def tool_level(user, tool):
    if not user or not user.is_authenticated:
        return 'none'
    if tool not in TOOLS:
        return 'manage'
    from .models import UserToolAccess
    override = UserToolAccess.all_companies.filter(company_id=user.company_id, user_id=user.pk, tool=tool).values_list('level', flat=True).first()
    level = override if override is not None else default_tool_level(user, tool)
    ceiling = company_tool_level(user, tool)
    return min((level, ceiling), key={'none': 0, 'view': 1, 'manage': 2}.get)


def can_manage_tool(user, tool):
    return tool_level(user, tool) == 'manage'


def view_app(view):
    module = getattr(view, '__module__', '')
    return module.split('.')[1] if module.startswith('apps.') else ''


def can_access_financials(user):
    return bool(user and user.is_authenticated and (user.is_superuser or user.role in ('admin', 'dean', 'director')))


def can_access_payroll(user):
    return bool(user and user.is_authenticated and (user.is_superuser or user.role in ('admin', 'dean')))


def can_access_app(user, app, method='GET'):
    if app not in TOOLS:
        return True
    level = tool_level(user, app)
    return level == 'manage' if method not in ('GET', 'HEAD', 'OPTIONS') else level != 'none'


class FinancialAccess(BasePermission):
    message = 'Your role does not allow access to sensitive financial data.'

    def has_permission(self, request, view):
        return can_access_app(request.user, view_app(view), request.method)


class ToolPermission(BasePermission):
    message = 'Your company administrator has not granted access for this tool or action.'

    def has_permission(self, request, view):
        return bool(request.user.is_authenticated and can_access_app(request.user, view_app(view), request.method))


def filter_navigation(items, user, include_locked=False):
    from django.urls import resolve, Resolver404
    from urllib.parse import urlsplit
    result = []
    for item in items:
        try:
            app = resolve(urlsplit(item['url']).path).app_name
        except Resolver404:
            app = ''
        if can_access_app(user, app):
            result.append(item)
        elif include_locked:
            result.append({**item, 'locked': True, 'lock_reason': 'Contact the platform administrator to enable this tool for your company.' if company_tool_level(user, app) == 'none' else 'Ask your company administrator for access to this tool.'})
    return result
