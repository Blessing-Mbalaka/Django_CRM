from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render

from apps.companies.tenancy import require_company_admin
from .access_policy import TOOLS, default_tool_level
from .models import User, UserToolAccess, ToolAccessAudit


class ToolAccessForm(forms.Form):
    def __init__(self, *args, member, **kwargs):
        super().__init__(*args, **kwargs)
        overrides = dict(UserToolAccess.objects.filter(user=member).values_list('tool', 'level'))
        for key, label in TOOLS.items():
            default = default_tool_level(member, key)
            self.fields[key] = forms.ChoiceField(label=label, choices=[('default', f'Role default ({default})'),
                ('none', 'No access'), ('view', 'View only'), ('manage', 'View and manage')],
                initial=overrides.get(key, 'default'), widget=forms.Select(attrs={'class': 'form-select'}))


@login_required
def user_tool_access(request, pk):
    require_company_admin(request.user)
    member = get_object_or_404(User.objects, pk=pk, company=request.company)
    if member.pk == request.user.pk or member.is_superuser:
        raise PermissionDenied('You cannot change your own tool permissions or a platform superadmin account here.')
    form = ToolAccessForm(request.POST if request.method == 'POST' else None, member=member)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            member = User.objects.select_for_update().get(pk=member.pk, company=request.company)
            for tool, level in form.cleaned_data.items():
                old = UserToolAccess.objects.filter(user=member, tool=tool).first()
                previous = old.level if old else 'default'
                if previous == level:
                    continue
                if level == 'default':
                    if old: old.delete()
                else:
                    UserToolAccess.objects.update_or_create(user=member, tool=tool,
                        defaults={'level': level, 'granted_by': request.user})
                ToolAccessAudit.objects.create(user=member, actor=request.user, tool=tool,
                                               old_level=previous, new_level=level)
        messages.success(request, 'Tool access saved. Changes apply to the next request, including existing sessions and API tokens.')
        return redirect('accounts:user_tool_access', pk=member.pk)
    return render(request, 'accounts/tool_access.html', {'member': member, 'form': form,
        'audit': ToolAccessAudit.objects.filter(user=member).select_related('actor').order_by('-created_at')[:20]})
