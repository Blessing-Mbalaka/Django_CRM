from django.contrib import messages
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from apps.companies.models import Company
from apps.companies.tenancy import company_context, require_company_admin
from .invitations import accept_invitation, cancel_mail, find_invitation, issue_invitation, valid_invitation
from .models import EmployeeInvitation, User
from .verification import verification_origin


@never_cache
@require_http_methods(['GET', 'POST'])
def accept_invitation_view(request, token):
    invitation = find_invitation(token)
    state = 'confirm' if valid_invitation(invitation) else 'invalid'
    form = SetPasswordForm(invitation.user, request.POST or None) if state == 'confirm' else None
    if form:
        for field in form.fields.values():
            field.widget.attrs['class'] = 'form-control'
    if request.method == 'POST' and form and form.is_valid():
        state = 'accepted' if accept_invitation(token, form.cleaned_data['new_password1']) else 'invalid'
    response = render(request, 'accounts/accept_invitation.html', {'state': state, 'form': form, 'invitation': invitation if state != 'invalid' else None})
    response['Referrer-Policy'] = 'same-origin'
    return response


@login_required
@require_POST
def invitation_action(request, pk):
    require_company_admin(request.user)
    with transaction.atomic(), company_context(request.company):
        Company.objects.select_for_update().get(pk=request.company.pk)
        user = get_object_or_404(User.objects.select_for_update(), pk=pk, invitation_pending=True)
        if request.POST.get('action') == 'cancel':
            EmployeeInvitation.objects.filter(user=user, accepted_at__isnull=True, cancelled_at__isnull=True).update(cancelled_at=timezone.now())
            cancel_mail(user)
            user.is_active = False
            user.save(update_fields=['is_active'])
            messages.success(request, 'Invitation cancelled. This account cannot sign in.')
        elif request.POST.get('action') == 'resend':
            invitation = issue_invitation(user, inviter=request.user, origin=verification_origin(request))
            messages.info(request, 'A replacement invitation has been queued.' if invitation else 'Wait at least 60 seconds between invitations; at most 30 per company per hour. Cancelled or inactive accounts cannot receive invitations.')
    return redirect('accounts:company_users')
