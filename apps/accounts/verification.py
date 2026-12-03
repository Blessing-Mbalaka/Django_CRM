import hashlib
import secrets
from datetime import timedelta
from urllib.parse import urlsplit
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import F
from django.urls import reverse
from django.utils import timezone
from apps.companies.models import EmailNotification
from apps.companies.notifications import queue_notification, welcome_business
from apps.companies.tenancy import company_context
from .models import User, EmailVerification, LoginAttempt


def masked_email(value):
    local, _, domain = value.partition('@')
    return (local[:1]+'***@'+domain) if domain else ''


def verification_origin(request=None):
    origin = settings.PUBLIC_APP_URL.rstrip('/') or (request.build_absolute_uri('/').rstrip('/') if request else '')
    parts = urlsplit(origin)
    if parts.scheme not in ('http','https') or not parts.netloc or parts.username or parts.password:
        raise ValueError('Configure PUBLIC_APP_URL before sending verification links.')
    return origin


def request_verification(user, *, origin, force=False, test=False):
    try:
        validate_email(user.email)
    except ValidationError:
        return None
    if user.invitation_pending or not user.is_active or not user.company.is_active or user.email_is_verified:
        return None
    now = timezone.now()
    with transaction.atomic(), company_context(user.company_id):
        user = User.all_companies.select_for_update().select_related('company').get(pk=user.pk)
        if user.invitation_pending or user.email_is_verified or not user.is_active or not user.company.is_active:
            return None
        try:
            validate_email(user.email)
        except ValidationError:
            return None
        latest = EmailVerification.objects.filter(user=user).order_by('-created_at').first()
        if latest and latest.email.casefold() == user.email.strip().casefold() and latest.verification_version == user.verification_version and not force and latest.created_at > now-timedelta(seconds=settings.EMAIL_VERIFICATION_RESEND_SECONDS):
            return None
        EmailVerification.objects.filter(user=user,consumed_at__isnull=True).update(consumed_at=now)
        EmailNotification.objects.filter(kind='email_verification',event_key__startswith=f'verify:{user.pk}:',status__in=['pending','failed']).update(status='cancelled')
        token = secrets.token_urlsafe(32)
        challenge = EmailVerification.objects.create(user=user,email=user.email.strip(),token_hash=hashlib.sha256(token.encode()).hexdigest(),
            verification_version=user.verification_version,expires_at=now+timedelta(seconds=settings.EMAIL_VERIFICATION_TTL_SECONDS))
        url = origin.rstrip('/') + reverse('accounts:verify_email',kwargs={'token':token})
        queue_notification(company=user.company,recipient=challenge.email,kind='email_verification',
            data={'name':user.get_full_name() or user.username,'action_url':url,'action_label':'Verify email address',
                  'details':([('Mentor email',user.email),('Sign-in','Use your email and password; no company code required')] if hasattr(user,'mentor_profile') else [('Company',user.company.name),('Sign-in email',user.email),('Sign-in','Use your email and password')]) + [('Link validity','24 hours; a resend invalidates previous links')]+([('Test account','This verifies only an isolated test account. It has no login password and does not unlock an existing account.')] if test else [])},
            event_key=f'verify:{user.pk}:{challenge.pk}',test=test,expires_at=challenge.expires_at)
    return challenge


def find_challenge(token):
    if not 32 <= len(token) <= 120:
        return None
    return EmailVerification.all_companies.select_related('user','user__company').filter(
        token_hash=hashlib.sha256(token.encode()).hexdigest(),company_id=F('user__company_id')).first()


def valid_challenge(challenge):
    return bool(challenge and challenge.consumed_at is None and challenge.expires_at > timezone.now()
        and challenge.user.is_active and challenge.user.company.is_active
        and challenge.user.email.strip().casefold() == challenge.email.casefold()
        and challenge.user.verification_version == challenge.verification_version)


def confirm_verification(token):
    candidate = find_challenge(token)
    if not candidate:
        return False
    with transaction.atomic(), company_context(candidate.company_id):
        # Keep lock order consistent with user saves and resends.
        user = User.all_companies.select_for_update().select_related('company').get(pk=candidate.user_id)
        challenge = EmailVerification.all_companies.select_for_update().get(pk=candidate.pk)
        challenge.user = user
        if not valid_challenge(challenge) or user.email_is_verified:
            return False
        user.verified_email = user.email.strip()
        user.email_verified_at = timezone.now()
        user.save(update_fields=['verified_email','email_verified_at'])
        challenge.consumed_at = timezone.now()
        challenge.save(update_fields=['consumed_at'])
        EmailNotification.objects.filter(kind='email_verification',event_key__startswith=f'verify:{user.pk}:',status__in=['pending','failed']).update(status='cancelled')
        if user.role == User.Role.ADMIN and not hasattr(user,'mentor_profile'):
            welcome_business(user.company,user)
    return True


def resend_limited(request):
    key = hashlib.sha256(('verification-resend:'+request.META.get('REMOTE_ADDR','')).encode()).hexdigest()
    cutoff = timezone.now()-timedelta(hours=1)
    if LoginAttempt.objects.filter(key=key,created_at__gte=cutoff).count() >= 20:
        return True
    LoginAttempt.objects.create(key=key)
    return False


def registration_limited(request):
    key = hashlib.sha256(('registration:'+request.META.get('REMOTE_ADDR','')).encode()).hexdigest()
    return LoginAttempt.objects.filter(key=key,created_at__gte=timezone.now()-timedelta(hours=1)).count() >= 10


def record_registration(request):
    key = hashlib.sha256(('registration:'+request.META.get('REMOTE_ADDR','')).encode()).hexdigest()
    LoginAttempt.objects.create(key=key)
