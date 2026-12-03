from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.contrib import messages
from django.core.paginator import Paginator
from django.utils.crypto import get_random_string

from apps.core.decorators import management_required, exec_required
from apps.centres.models import Centre
from functionalities.people import services
from apps.accounts.models import User
from apps.staff.models import StaffProfile
from .forms import StaffProfileForm


@login_required
def staff_list(request):
    centre_id = request.GET.get('department') or request.GET.get('centre')
    search = request.GET.get('q')
    qs = services.get_staff_directory(centre_id=centre_id, search=search)
    paginator = Paginator(qs, 25)
    page_obj = paginator.get_page(request.GET.get('page'))
    return render(request, 'staff/list.html', {
        'staff':          page_obj,
        'page_obj':       page_obj,
        'search':         search or '',
        'centre_filter':  centre_id or '',
        'centres':        Centre.objects.filter(is_active=True).order_by('name'),
    })


@login_required
def staff_detail(request, pk):
    member = get_object_or_404(User, pk=pk)
    return render(request, 'staff/detail.html', {'member': member})


@login_required
@exec_required
def staff_create(request):
    messages.info(request, 'Invite employees from Company team. They will set their own password using the emailed invitation.')
    return redirect('accounts:company_users')


@login_required
@exec_required
def staff_edit(request, pk):
    member = get_object_or_404(User, pk=pk)
    if member.is_superuser and not request.user.is_superuser:
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied('Platform administrator accounts cannot be edited here.')
    form = StaffProfileForm(request.POST or None, instance=member)
    if member.pk == request.user.pk:
        form.fields['is_active'].disabled = True
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f'Staff member "{member.get_full_name()}" updated.')
        return redirect('staff:detail', pk=member.pk)
    return render(request, 'staff/form.html', {'form': form, 'action': 'Edit', 'object': member})


@login_required
@exec_required
def staff_delete(request, pk):
    member = get_object_or_404(User, pk=pk)
    if member.pk == request.user.pk or member.is_superuser:
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied('You cannot deactivate this account.')
    if request.method == 'POST':
        name = member.get_full_name()
        member.is_active = False
        member.save()
        messages.success(request, f'Staff member "{name}" deactivated.')
        return redirect('staff:list')
    return render(request, 'confirm_delete.html', {
        'object': member,
        'object_name': member.get_full_name(),
        'cancel_url': 'staff:detail',
        'cancel_pk': member.pk,
    })
