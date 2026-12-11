from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render

from apps.companies.tenancy import require_company_admin
from .access_policy import TOOLS, default_tool_level, company_tool_level
from .models import User, UserToolAccess, ToolAccessAudit


class ToolAccessForm(forms.Form):
    def __init__(self, *args, member, **kwargs):
        super().__init__(*args, **kwargs)
        self.member = member
        overrides = dict(UserToolAccess.objects.filter(user=member).values_list('tool', 'level'))
        for key, label in TOOLS.items():
            default = default_tool_level(member, key)
            self.fields[key] = forms.ChoiceField(label=label, choices=[('default', f'Role default ({default})'),
                ('none', 'No access'), ('view', 'View only'), ('manage', 'View and manage')],
                initial=overrides.get(key, 'default'), widget=forms.Select(attrs={'class': 'form-select'}))


    def clean(self):
        data = super().clean()
        for tool, level in data.items():
            ceiling = company_tool_level(self.member, tool)
            if level != 'default' and {'none':0,'view':1,'manage':2}[level] > {'none':0,'view':1,'manage':2}[ceiling]:
                self.add_error(tool, 'This access is not included in your company plan. Contact the platform administrator.')
        return data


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


@login_required
def company_plan_access(request, pk):
    from apps.academy.permissions import is_academy_manager
    from apps.academy.models import Course, CourseEnrollment
    from apps.companies.models import Company
    from apps.companies.tenancy import company_context
    from .models import CompanyToolAccess
    if not is_academy_manager(request.user):
        raise PermissionDenied('Only platform administrators can configure company entitlements and course assignments.')
    company = get_object_or_404(Company, pk=pk)
    class PlanForm(forms.Form):
        courses = forms.ModelMultipleChoiceField(queryset=Course.objects.filter(is_published=True), required=False,
            help_text='Assign selected courses to all active company members. Existing progress is preserved.')
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            current = dict(CompanyToolAccess.objects.filter(company=company).values_list('tool', 'level'))
            for tool, label in TOOLS.items():
                self.fields[tool] = forms.ChoiceField(label=label, choices=[('none','Locked'), ('view','View only'), ('manage','View and manage')], initial=current.get(tool, 'manage'))
    form = PlanForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            Company.objects.select_for_update().get(pk=company.pk)
            for tool in TOOLS:
                CompanyToolAccess.objects.update_or_create(company=company, tool=tool, defaults={'level': form.cleaned_data[tool]})
            with company_context(company):
                for member in User.objects.filter(is_active=True, mentor_profile__isnull=True):
                    for course in form.cleaned_data['courses']:
                        CourseEnrollment.objects.get_or_create(user=member, course=course)
        messages.success(request, 'Company tool limits saved and selected courses assigned. Existing progress is preserved.')
        return redirect('accounts:company_plan_access', pk=company.pk)
    return render(request, 'accounts/company_plan.html', {'form': form, 'target_company': company})
