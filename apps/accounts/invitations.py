"""Company-bound, single-use employee invitations. Raw tokens live only in email."""
import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.urls import reverse
from django.utils import timezone

from apps.companies.models import Company, EmailNotification
from apps.companies.notifications import queue_notification
from apps.companies.tenancy import company_context, require_company_admin
from .models import EmployeeInvitation, User


def cancel_mail(user):
    EmailNotification.objects.filter(kind='employee_invitation', event_key__startswith=f'invite:{user.pk}:',
                                     status__in=['pending', 'failed']).update(status='cancelled')


def issue_invitation(user, *, inviter, origin):
    require_company_admin(inviter)
    with transaction.atomic(), company_context(inviter.company_id):
        company = Company.objects.select_for_update().get(pk=inviter.company_id)
        user = User.objects.select_for_update().get(pk=user.pk)
        user.company = company
        if not inviter.is_active or not company.is_active or not user.is_active or not user.invitation_pending:
            return None
        if EmployeeInvitation.objects.filter(created_at__gte=timezone.now()-timedelta(hours=1)).count() >= 30:
            return None
        latest = EmployeeInvitation.objects.filter(user=user).order_by('-created_at').first()
        now = timezone.now()
        if latest and latest.created_at > now - timedelta(seconds=60):
            return None
        EmployeeInvitation.objects.filter(user=user, accepted_at__isnull=True, cancelled_at__isnull=True).update(cancelled_at=now)
        cancel_mail(user)
        token = secrets.token_urlsafe(32)
        invitation = EmployeeInvitation.objects.create(user=user, invited_by=inviter, email=user.email.strip(),
            role=user.role, verification_version=user.verification_version,
            token_hash=hashlib.sha256(token.encode()).hexdigest(), expires_at=now + timedelta(days=3))
        queue_notification(company=user.company, recipient=invitation.email, kind='employee_invitation',
            data={'name': user.get_full_name() or user.username, 'action_label': 'Accept invitation and set password',
                  'action_url': origin.rstrip('/') + reverse('accounts:accept_invitation', kwargs={'token': token}),
                  'details': [('Company', user.company.name), ('Sign-in email', user.email),
                              ('Sign-in', 'Use your email and password'), ('Assigned role', user.get_role_display()),
                              ('Link validity', '3 days; a resend replaces the previous invitation')]},
            event_key=f'invite:{user.pk}:{invitation.pk}', expires_at=invitation.expires_at)
        return invitation


def find_invitation(token):
    if not 32 <= len(token) <= 120:
        return None
    return EmployeeInvitation.all_companies.select_related('user', 'user__company').filter(
        token_hash=hashlib.sha256(token.encode()).hexdigest(), company_id=F('user__company_id')).first()


def valid_invitation(invitation):
    return bool(invitation and not invitation.accepted_at and not invitation.cancelled_at
        and invitation.expires_at > timezone.now() and invitation.user.is_active
        and invitation.user.company.is_active and invitation.user.invitation_pending
        and invitation.email.casefold() == invitation.user.email.strip().casefold()
        and invitation.role == invitation.user.role
        and invitation.verification_version == invitation.user.verification_version)


def accept_invitation(token, password):
    candidate = find_invitation(token)
    if not candidate:
        return False
    with transaction.atomic(), company_context(candidate.company_id):
        # Company lock serialises acceptance with company deactivation.
        company = Company.objects.select_for_update().get(pk=candidate.company_id)
        user = User.all_companies.select_for_update().get(pk=candidate.user_id)
        invitation = EmployeeInvitation.objects.select_for_update().get(pk=candidate.pk)
        user.company = company
        invitation.user = user
        if not valid_invitation(invitation):
            return False
        from django.contrib.auth.password_validation import validate_password
        validate_password(password, user)
        user.set_password(password)
        user.verified_email = user.email.strip()
        user.email_verified_at = timezone.now()
        user.invitation_pending = False
        user.session_version += 1
        user.save(update_fields=['password', 'verified_email', 'email_verified_at', 'invitation_pending', 'session_version'])
        from rest_framework.authtoken.models import Token
        Token.objects.filter(user=user).delete()
        invitation.accepted_at = timezone.now()
        invitation.save(update_fields=['accepted_at'])
        cancel_mail(user)
        return True
