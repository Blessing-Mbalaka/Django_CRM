from datetime import timedelta
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.core.exceptions import ValidationError
from apps.companies.notifications import queue_notification
from .models import MentorInvitation
from apps.companies.models import EmailNotification
from uuid import uuid4


def queue_invitation_email(invitation, origin, event_key):
    url = origin + reverse('accounts:mentor_invitation_response', args=[invitation.token])
    return queue_notification(company=invitation.invited_by.company, recipient=invitation.email, kind='mentor_invitation',
        data={'name': invitation.name, 'details': [('Invitation', 'Complete your mentor profile after accepting'), ('Expires', invitation.expires_at.strftime('%d %B %Y'))],
              'action_url': url+'?decision=accept', 'action_label': 'Accept invitation',
              'secondary_url': url+'?decision=reject', 'secondary_label': 'Reject invitation'},
        event_key=event_key, expires_at=invitation.expires_at)


@transaction.atomic
def invite_mentor(data, inviter, origin):
    email = data['email'].strip().casefold()
    now = timezone.now()
    MentorInvitation.objects.filter(email=email, status__in=['pending', 'accepted'], expires_at__lte=now).update(status='expired')
    if MentorInvitation.objects.filter(email=email, status__in=['pending', 'accepted']).exists():
        raise ValidationError('This email already has an open invitation.')
    invitation = MentorInvitation.objects.create(
        email=email, name=data['name'], invited_by=inviter,
        profile_data={key: value for key, value in data.items() if key not in ('name', 'email')},
        expires_at=now+timedelta(days=14),
    )
    queue_invitation_email(invitation, origin, f'mentor-invitation:{invitation.pk}')
    return invitation


@transaction.atomic
def resend_mentor_invitation(invitation_id, origin):
    invitation = MentorInvitation.objects.select_for_update().select_related('invited_by__company').get(pk=invitation_id)
    if invitation.status not in ('pending', 'expired'):
        raise ValidationError('Only pending or expired invitations can be resent. Registered mentors use password recovery.')
    from django.db.models import Q
    prefix = f'mentor-invitation:{invitation.pk}'
    messages = EmailNotification.all_companies.filter(Q(event_key=prefix) | Q(event_key__startswith=prefix+':'))
    if messages.filter(created_at__gt=timezone.now()-timedelta(seconds=60)).exists():
        raise ValidationError('Please wait a minute before resending this invitation.')
    messages.filter(status__in=['pending', 'failed']).update(status='cancelled', text_body='', html_body='')
    invitation.token = uuid4()
    invitation.expires_at = timezone.now()+timedelta(days=14)
    invitation.status = 'pending'
    invitation.save(update_fields=['token', 'expires_at', 'status'])
    queue_invitation_email(invitation, origin, prefix+':'+str(invitation.token))
    return invitation


def registration_invitation(request):
    token = request.session.get('mentor_invitation_token')
    if not token:
        return None
    return MentorInvitation.objects.filter(token=token, status='accepted', expires_at__gt=timezone.now()).first()
