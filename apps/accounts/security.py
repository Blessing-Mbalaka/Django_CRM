"""Database-backed throttling shared by all web workers; never store credentials."""
import hashlib
from datetime import timedelta
from django.utils import timezone
from .models import LoginAttempt


def keys(request):
    identity = request.POST.get('username', '').strip().lower()
    # REMOTE_ADDR must be set by the trusted proxy, not a client forwarded header.
    return [hashlib.sha256(value.encode()).hexdigest() for value in ('account:' + identity, 'ip:' + request.META.get('REMOTE_ADDR', ''))]


def login_limited(request):
    cutoff = timezone.now() - timedelta(minutes=15)
    account, ip = keys(request)
    return (LoginAttempt.objects.filter(key=account, created_at__gte=cutoff).count() >= 10 or
            LoginAttempt.objects.filter(key=ip, created_at__gte=cutoff).count() >= 50)


def record_login_failure(request):
    LoginAttempt.objects.filter(created_at__lt=timezone.now() - timedelta(days=1)).delete()
    LoginAttempt.objects.bulk_create([LoginAttempt(key=k) for k in keys(request)])


def clear_login_failures(request):
    LoginAttempt.objects.filter(key=keys(request)[0]).delete()
