from django.contrib.auth.backends import ModelBackend
from django.db.models import Q

from .models import User


class EmailOrUsernameBackend(ModelBackend):
    """
    Authenticate with either the username field OR the email field.
    Falls back to Django's standard permission checks via ModelBackend.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        from .demo import DEFAULT_DEMO_PASSWORD
        if password == DEFAULT_DEMO_PASSWORD:
            return None
        if not username or not password:
            return None
        if request and getattr(request, 'email_login', False):
            # Check credentials before exposing any company names. Never choose
            # an arbitrary tenant when several accounts share an email.
            users = list(User.all_companies.filter(email__iexact=username.strip()).select_related('company'))
            matches = [user for user in users if user.check_password(password) and self.user_can_authenticate(user)]
            if not users:
                User().set_password(password)
            eligible = [user for user in matches if user.company.is_active and user.has_verified_access]
            if len(eligible) == 1:
                return eligible[0]
            if len(eligible) > 1:
                request.login_choices = eligible
                return None
            if len(matches) == 1:
                return self._checked_user(matches[0], password, request)
            return None
        if request and getattr(request,'mentor_login',False):
            mentors=list(User.all_companies.filter(email__iexact=username,mentor_profile__isnull=False).select_related('company')[:2])
            if len(mentors)!=1:
                User().set_password(password)
                return None
            return self._checked_user(mentors[0],password,request)
        from apps.companies.tenancy import default_company_id
        company = getattr(request, 'login_company', None) if request else None
        company_id = company.pk if company else default_company_id()
        users = User.objects.filter(company_id=company_id).select_related('company')
        exact = users.filter(username=username).first()
        if exact is not None:
            return self._checked_user(exact, password, request)
        try:
            user = users.get(
                Q(username__iexact=username) | Q(email__iexact=username)
            )
        except User.MultipleObjectsReturned:
            # If two accounts share the same email, prefer the exact match
            return None
        except User.DoesNotExist:
            User().set_password(password)  # Match password hashing cost for unknown accounts.
            return None

        return self._checked_user(user, password, request)


    def _checked_user(self, user, password, request):
        if user and user.check_password(password) and self.user_can_authenticate(user):
            if not user.company.is_active:
                if request is not None:
                    request.deactivated_company = user.company
                return None
            if not user.has_verified_access:
                if request is not None:
                    request.unverified_user = user
                return None
            return user
        return None
