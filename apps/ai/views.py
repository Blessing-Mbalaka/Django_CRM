from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from functionalities.ai.services import get_ai_insights_context, run_ai_alert_pipeline, check_training_readiness


@login_required
def studio_view(request, section='advisor'):
    """Company-configurable SME bot and source review workspace."""
    from django.http import Http404
    from django.urls import reverse
    sections = [('advisor', 'SME Advisor'), ('agents', 'Agent Studio'), ('page-bots', 'Page SME Bots'), ('business', 'Company & Compliance'),
        ('maturity', 'Maturity Advisor'), ('knowledge', 'Knowledge Base'), ('configuration', 'AI Configuration'), ('workflows', 'Workflows'), ('background-tasks', 'Background tasks'), ('history', 'My Run History')]
    if not request.user.is_superuser:
        sections = [(key, label) for key, label in sections if key != 'configuration']
    if section not in dict(sections):
        raise Http404()
    icons = {
        'page-bots': 'M12 3v3M6 6h12a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2M8 11h1M15 11h1M8 16h8',
        'advisor': 'M5 4h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9l-5 3v-3a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h1M7 9h10M7 13h6',
        'agents': 'M12 3v3M10 3h4M6 6h12a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2M1 10v5M23 10v5M8 10v2M16 10v2M8 16h8',
        'business': 'M12 2 3 6v6c0 5 4 8 9 10 5-2 9-5 9-10V6l-9-4ZM8 12l3 3 5-6',
        'knowledge': 'M12 5v16M12 5C9 3 5 3 2 4v15c3-1 7-1 10 2 3-3 7-3 10-2V4c-3-1-7-1-10 1M5 8h4M5 12h4M15 8h4M15 12h4',
        'configuration': 'M4 3v5M4 12v9M12 3v11M12 18v3M20 3v2M20 9v12M1 8h6v4H1ZM9 14h6v4H9ZM17 5h6v4h-6Z',
        'workflows': 'M3 3h6v6H3ZM15 3h6v6h-6ZM9 15h6v6H9ZM6 9v3h12V9M12 12v3',
        'maturity': 'M3 21h18M5 17h4v4H5ZM10 12h4v9h-4ZM15 7h4v14h-4ZM4 10l6-6 4 2 6-4',
        'history': 'M3 11a9 9 0 1 1 2 7M3 4v7h7M12 7v5l3 2',
        'background-tasks': 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 7v5l3 2',
    }
    items = [{'label': label, 'section': key, 'url': reverse('ai:studio') if key == 'advisor' else reverse('ai:studio-section', kwargs={'section': key}),
        'is_active': key == section, 'svg_path': icons[key]} for key, label in sections]
    template = 'ai/page_bots.html' if section == 'page-bots' else 'ai/studio.html'
    return render(request, template, {'bot_section': section, 'bot_navigation': [{'key': 'bot', 'label': 'SME Bot', 'items': items}]})


@login_required
def insights_view(request):
    """Render the AI Insights dashboard page."""
    if request.method == "POST" and request.POST.get("action") == "run_pipeline":
        summary = run_ai_alert_pipeline()
        run_msg = (
            f"AI pipeline complete — {summary['churn_created']} churn alert(s) "
            f"and {summary['dormancy_created']} dormancy alert(s) created."
        )
    else:
        run_msg = None

    context = get_ai_insights_context()
    context["run_msg"] = run_msg
    context["readiness"] = check_training_readiness()
    return render(request, "ai/insights.html", context)
