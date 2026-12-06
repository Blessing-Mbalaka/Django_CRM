from functionalities.crm_core.navigation import get_crm_navigation, get_suite_navigation


CRM_SHELL_NAMESPACES = frozenset({
    'clients', 'engagements', 'sales', 'expenses', 'finance', 'accounting',
    'analytics', 'products', 'purchasing', 'alerts', 'communication', 'ai',
    'staff', 'centres', 'centres_legacy', 'payroll', 'admin_panel',
    'find_smes',
})

ACTIVE_CRM_LABELS = {
    'find_smes': 'Find SMEs',
    'clients': 'Customers',
    'engagements': 'Engagements',
    'sales': 'Sales Orders',
    'expenses': 'Expense Tracking',
    'finance': 'Financial Overview',
    'accounting': 'Accounting',
    'analytics': 'Reports & Analytics',
    'products': 'Products & Services',
    'purchasing': 'Purchasing',
    'alerts': 'Alerts',
    'communication': 'Communication Health',
    'ai': 'AI Insights',
    'staff': 'Staff',
    'centres': 'Departments',
    'centres_legacy': 'Departments',
    'payroll': 'Payroll Management',
    'admin_panel': 'System Admin',
}


def suite_navigation(request):
    if not request.user.is_authenticated:
        return {
            'suite_navigation': [], 'crm_navigation': [], 'use_crm_shell': False,
            'active_crm_namespace': '', 'project_notifications': [],
            'project_notification_count': 0,
        }

    from apps.tasks.models import ProjectNotification
    namespace = getattr(request.resolver_match, 'namespace', '') or ''
    use_crm_shell = namespace in CRM_SHELL_NAMESPACES or (namespace == 'accounts' and request.resolver_match.url_name in ('profile', 'change_password'))
    crm_navigation = []
    if use_crm_shell:
        active_label = ACTIVE_CRM_LABELS.get(namespace)
        if namespace == 'ai' and getattr(request.resolver_match, 'url_name', '') == 'studio':
            active_label = 'SME Bot & Agent Studio'
        crm_navigation = [
            {
                **group,
                'items': [
                    {**item, 'is_active': item['label'] == active_label}
                    for item in group['items']
                ],
            }
            for group in get_crm_navigation(request.user)
        ]
    if namespace == 'accounts' and use_crm_shell:
        from apps.academy.permissions import is_academy_manager
        from functionalities.crm_core.navigation import DEFAULT_SME_ICON, SME_ICON_PATHS
        from django.urls import reverse
        routes = [('dashboard', 'Dashboard', 'bi-boxes'), ('learning', 'My Learning', 'bi-mortarboard'),
                  ('paths', 'Learning Paths', 'bi-kanban'), ('courses', 'Courses', 'bi-journal-text'),
                  ('diagnostics', 'Business Diagnostic', 'bi-clipboard-data'), ('resources', 'Templates & Resources', 'bi-folder2-open'),
                  ('tools', 'Business Tools', 'bi-boxes'), ('funding', 'Funding', 'bi-cash-coin'),
                  ('events', 'Events', 'bi-building'), ('community', 'Community', 'bi-chat-dots'),
                  ('certificates', 'Certificates', 'bi-shield-check')]
        if is_academy_manager(request.user):
            routes.append(('manage', 'Administration', 'bi-shield-check'))
        items = [{'label': label, 'url': reverse('academy:index') + '#' + route,
                  'svg_path': SME_ICON_PATHS.get(icon, DEFAULT_SME_ICON)} for route, label, icon in routes]
        if not is_academy_manager(request.user):
            items.append({'label': 'Mentorship', 'url': reverse('academy:mentor_matching'), 'svg_path': SME_ICON_PATHS['bi-people']})
        for item in items:
            if item['label'] == 'Funding':
                item['url'] = reverse('academy:funding_directory')
        if request.user.is_superuser or request.user.role in ('admin', 'dean'):
            items.append({'label': 'Manage team accounts', 'url': reverse('accounts:company_users'), 'svg_path': SME_ICON_PATHS['bi-people']})
        crm_navigation = [{'key': 'academy', 'label': 'SME Academy', 'items': items}]
    from apps.accounts.access_policy import can_access_app, tool_level, TOOLS
    active_tool = 'centres' if namespace == 'centres_legacy' else namespace
    access = tool_level(request.user, active_tool) if active_tool in TOOLS else 'manage'
    notifications = ProjectNotification.objects.filter(recipient=request.user).select_related('project')[:8]
    from apps.academy.funding_directory import unseen_opportunities
    funding_unseen = unseen_opportunities(request.user) if request.user.has_verified_access else None
    return {
        'tool_access_level': access,
        'show_page_bot': request.user.has_verified_access and can_access_app(request.user, 'ai'),
        'can_view_alerts': can_access_app(request.user, 'alerts'),
        'suite_navigation': get_suite_navigation(request.user),
        'crm_navigation': crm_navigation,
        'use_crm_shell': use_crm_shell,
        'tool_sidebar_title': 'SME Academy' if namespace == 'accounts' and use_crm_shell else '',
        'active_crm_namespace': namespace if use_crm_shell else '',
        'project_notifications': notifications,
        'funding_notification_count': funding_unseen.count() if funding_unseen is not None else 0,
        'funding_notifications': list(funding_unseen[:5]) if funding_unseen is not None else [],
        'project_notification_count': ProjectNotification.objects.filter(
            recipient=request.user,
            is_read=False,
        ).count(),
    }
