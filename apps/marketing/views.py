from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from apps.accounts.access_policy import can_manage_tool


@login_required
def index(request):
    can_manage = can_manage_tool(request.user, 'marketing')
    return render(request, "marketing/index.html", {
        "marketing_config": {
            "apiBase": "/api/v1/marketing/",
            "canManage": can_manage,
            "academyUrl": "/academy/#tools",
        },
    })
