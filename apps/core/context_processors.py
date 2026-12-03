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
    use_crm_shell = namespace in CRM_SHELL_NAMESPACES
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
        'active_crm_namespace': namespace if use_crm_shell else '',
        'project_notifications': notifications,
        'funding_notification_count': funding_unseen.count() if funding_unseen is not None else 0,
        'funding_notifications': list(funding_unseen[:5]) if funding_unseen is not None else [],
        'project_notification_count': ProjectNotification.objects.filter(
            recipient=request.user,
            is_read=False,
        ).count(),
    }
