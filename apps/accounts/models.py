from django.contrib.auth.models import AbstractUser
from django.db import models
from apps.companies.models import CompanyOwnedModel, Company
from .managers import CompanyUserManager
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.db.models.functions import Lower


class User(CompanyOwnedModel, AbstractUser):
    profile_completion_required = models.BooleanField(default=False)
    """
    Extended User model with JBS role-based access control.
    Roles determine dashboard view, data visibility, and permissions.
    """

    class Role(models.TextChoices):
        CEO           = 'dean',        'CEO (Executive)'
        DIRECTOR      = 'director',    'Department Director'
        LEAD          = 'lead',        'Engagement Lead'
        ANALYST       = 'analyst',     'Analyst'
        STAFF         = 'staff',       'General Staff'
        ADMIN         = 'admin',       'Company Owner'

    username = models.CharField(max_length=150, validators=[UnicodeUsernameValidator()])

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.STAFF,
        verbose_name='System Role',
    )

    verified_email = models.EmailField(blank=True, editable=False)
    email_verified_at = models.DateTimeField(null=True, blank=True, editable=False)
    verification_version = models.PositiveIntegerField(default=0, editable=False)

    @property
    def email_is_verified(self):
        return bool(self.email_verified_at and self.email and self.verified_email.casefold() == self.email.strip().casefold())

    @property
    def has_verified_access(self):
        return self.email_is_verified and not self.invitation_pending

    invitation_pending = models.BooleanField(default=False, editable=False)

    session_version = models.PositiveIntegerField(default=0, editable=False)

    def get_session_auth_hash(self):
        return self._get_session_auth_hash(secret=None)

    def _get_session_auth_hash(self, secret=None):
        from django.utils.crypto import salted_hmac
        return salted_hmac('accounts.User.session', f'{self.password}:{self.session_version}', secret=secret, algorithm='sha256').hexdigest()

    phone = models.CharField(max_length=20, blank=True, verbose_name='Phone')
    job_title = models.CharField(max_length=120, blank=True, verbose_name='Job Title')
    centre = models.ForeignKey(
        'centres.Centre',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='users',
        verbose_name='Department',
    )
    avatar = models.ImageField(upload_to='avatars/', null=True, blank=True)
    objects = CompanyUserManager()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['company', 'username'], name='accounts_company_username')]
        verbose_name = 'User'
        verbose_name_plural = 'Users'
        ordering = ['last_name', 'first_name']

    def save(self, *args, **kwargs):
        from django.db import transaction
        from rest_framework.authtoken.models import Token
        with transaction.atomic():
            previous = type(self).all_companies.select_for_update().filter(pk=self.pk).first() if self.pk else None
            writes_email = kwargs.get('update_fields') is None or 'email' in kwargs['update_fields']
            email_changed = previous is not None and writes_email and previous.email.strip().casefold() != self.email.strip().casefold()
            verification_removed = previous is not None and previous.has_verified_access and not self.has_verified_access
            if email_changed:
                self.verified_email = ''
                self.email_verified_at = None
                self.verification_version = previous.verification_version + 1
                if kwargs.get('update_fields') is not None:
                    kwargs['update_fields'] = set(kwargs['update_fields']) | {'verified_email','email_verified_at','verification_version'}
            writes_access = kwargs.get('update_fields') is None or 'is_active' in kwargs['update_fields']
            revoked = (writes_access and previous is not None and previous.is_active and not self.is_active) or email_changed or verification_removed
            if revoked:
                self.session_version = previous.session_version + 1
                if kwargs.get('update_fields') is not None:
                    kwargs['update_fields'] = set(kwargs['update_fields']) | {'session_version'}
            result = super().save(*args, **kwargs)
            if email_changed and hasattr(self, 'mentor_profile'):
                MentorIdentity.all_companies.update_or_create(user_id=self.pk, defaults={
                    'company_id':self.company_id, 'email':self.email.strip().casefold()})
            if revoked:
                Token.objects.filter(user=self).delete()
            return result

    def __str__(self):
        return f'{self.get_full_name()} ({self.get_role_display()})'

    @property
    def is_ceo(self):
        return self.role == self.Role.CEO

    @property
    def is_dean(self):
        """Compatibility alias for integrations using the former role name."""
        return self.is_ceo

    @property
    def is_director(self):
        return self.role == self.Role.DIRECTOR

    @property
    def initials(self):
        parts = [self.first_name[:1], self.last_name[:1]]
        return ''.join(p.upper() for p in parts if p)



class LoginAttempt(models.Model):
    key = models.CharField(max_length=64, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)


class EmailVerification(CompanyOwnedModel):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='email_verifications')
    email = models.EmailField()
    token_hash = models.CharField(max_length=64, unique=True)
    verification_version = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)


class EmployeeInvitation(CompanyOwnedModel):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='employee_invitations')
    invited_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name='sent_employee_invitations')
    email = models.EmailField()
    role = models.CharField(max_length=20, choices=User.Role.choices)
    token_hash = models.CharField(max_length=64, unique=True)
    verification_version = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)


class CompanyToolAccess(models.Model):
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='tool_entitlements')
    tool = models.CharField(max_length=30)
    level = models.CharField(max_length=10, choices=[('none', 'No access'), ('view', 'View'), ('manage', 'Manage')])

    class Meta:
        constraints = [models.UniqueConstraint(fields=['company', 'tool'], name='unique_company_tool_entitlement')]


class UserToolAccess(CompanyOwnedModel):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='tool_access_rules')
    tool = models.CharField(max_length=30)
    level = models.CharField(max_length=10, choices=[('none', 'No access'), ('view', 'View'), ('manage', 'Manage')])
    granted_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name='granted_tool_access')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['company', 'user', 'tool'], name='unique_company_user_tool')]


class ToolAccessAudit(CompanyOwnedModel):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='tool_access_history')
    actor = models.ForeignKey(User, on_delete=models.PROTECT, related_name='tool_access_changes')
    tool = models.CharField(max_length=30)
    old_level = models.CharField(max_length=10)
    new_level = models.CharField(max_length=10)
    created_at = models.DateTimeField(auto_now_add=True)


class MentorIdentity(CompanyOwnedModel):
    user = models.OneToOneField(User,on_delete=models.CASCADE,related_name='mentor_identity')
    email = models.EmailField(unique=True)

    class Meta:
        constraints = [models.UniqueConstraint(Lower('email'), name='unique_mentor_email_lower')]

    def save(self, *args, **kwargs):
        self.email = self.email.strip().casefold()
        return super().save(*args, **kwargs)
