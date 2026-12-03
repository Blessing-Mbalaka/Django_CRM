"""Explicit verified identities for synthetic tests, never used by application code."""
import hashlib
from django.utils import timezone


def verified_user(manager, *args, **kwargs):
    email = kwargs.get('email') or 'fixture-'+hashlib.sha256(str(kwargs.get('username',args)).encode()).hexdigest()[:16]+'@example.test'
    kwargs.update(email=email,verified_email=email.strip(),email_verified_at=timezone.now())
    return manager.create_user(*args,**kwargs)


def mark_fixture_verified(user):
    """Model a verified synthetic identity returned by a local seed command."""
    if not user.email:
        user.email='fixture-'+str(user.pk)+'@example.test'
        user.save(update_fields=['email'])
    user.verified_email=user.email.strip()
    user.email_verified_at=timezone.now()
    user.save(update_fields=['verified_email','email_verified_at'])
    return user


def verified_superuser(manager,*args,**kwargs):
    email=kwargs.get('email') or 'admin-fixture@example.test'
    kwargs.update(email=email,verified_email=email.strip(),email_verified_at=timezone.now())
    return manager.create_superuser(*args,**kwargs)
