from django.contrib import messages
from django.conf import settings
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.contrib.auth.views import PasswordResetView, PasswordResetConfirmView
from django.db import IntegrityError, transaction
from django.views.decorators.http import require_POST
from .models import User
from apps.companies.models import Company
from apps.companies.tenancy import company_context, require_company_admin

from .forms import LoginForm, ProfileUpdateForm, UJPasswordChangeForm, CompanyRegistrationForm, CompanyUserCreationForm, MentorRegistrationForm


def login_view(request, mentor=False):
    """Role-aware login — redirects to the academy landing page on success."""
    if request.user.is_authenticated:
        return redirect('academy:index')

    if request.method == 'POST':
        from .company_login import SESSION_KEY
        request.session.pop(SESSION_KEY, None)

    from .forms import MentorLoginForm
    login_form = MentorLoginForm if mentor else LoginForm
    login_template = 'accounts/mentor_login.html' if mentor else 'accounts/login.html'
    from .security import login_limited, record_login_failure, clear_login_failures
    if request.method == 'POST' and login_limited(request):
        response = render(request, login_template, {'form': login_form(request), 'login_error': 'Too many sign-in attempts. Please try again in 15 minutes.'}, status=429)
        response['Retry-After'] = '900'
        return response
    form = login_form(request, data=request.POST or None)
    if request.method == 'POST' and form.is_valid():
        clear_login_failures(request)
        login(request, form.get_user())
        messages.success(request, f'Welcome back, {form.get_user().get_full_name()} 👋')
        target = request.POST.get('next') or request.GET.get('next')
        if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
            return redirect(target)
        return redirect('academy:index')

    if request.method == 'POST':
        choices = getattr(request, 'login_choices', None)
        if choices:
            from .company_login import start_selection
            clear_login_failures(request)
            return start_selection(request, choices)
        unverified = getattr(request, 'unverified_user', None)
        if unverified:
            clear_login_failures(request)
            request.session['verification_user_id'] = unverified.pk
            return redirect('accounts:mentor_verification_required' if mentor else 'accounts:verification_required')
        inactive = getattr(request, 'deactivated_company', None)
        if inactive:
            request.session['deactivated_company_name'] = inactive.name
            return redirect('accounts:company_deactivated')
        record_login_failure(request)
    context = {'form': form}
    return render(request, 'accounts/mentor_login.html' if mentor else 'accounts/login.html', context)


def register_view(request, mentor=False):
    from apps.academy.mentor_invitations import registration_invitation
    from apps.academy.matching_forms import SME_FIELDS, MENTOR_FIELDS
    invitation = registration_invitation(request) if mentor else None
    if request.user.is_authenticated:
        if mentor and invitation:
            return render(request, 'accounts/mentor_signup_switch.html', {'invitation': invitation})
        return redirect('academy:index')
    initial = {}
    if invitation:
        initial = {**invitation.profile_data, 'email': invitation.email, 'first_name': invitation.name.split(' ', 1)[0],
                   'last_name': invitation.name.split(' ', 1)[1] if ' ' in invitation.name else '',
                   'expertise': invitation.profile_data.get('technical_expertise', '')[:255],
                   'industries': invitation.profile_data.get('industry_sector', '')}
    form = (MentorRegistrationForm if mentor else CompanyRegistrationForm)(request.POST or None, initial=initial)
    if invitation:
        form.fields['email'].disabled = True
    if request.method == 'POST' and form.is_valid():
        from .verification import registration_limited, record_registration
        if registration_limited(request):
            form.add_error(None, 'Too many registrations from this address. Please try again later.')
            response = render(request, 'accounts/register.html', {'form':form,'mentor_registration':mentor,'mentor_invitation':invitation},status=429)
            response['Retry-After']='3600'
            return response
        try:
            with transaction.atomic():
                record_registration(request)
                from uuid import uuid4
                code=('mentor-' if mentor else 'company-')+uuid4().hex
                practice=('Mentor practice' if mentor else 'New company')
                company_data = {}
                company = Company.objects.create(name=practice,slug=code,email=form.cleaned_data['email'],**company_data)
                with company_context(company):
                    owner = form.save(commit=False)
                    owner.first_name = initial.get('first_name', '')
                    owner.last_name = initial.get('last_name', '')
                    owner.profile_completion_required = True
                    owner.company = company
                    owner.role = User.Role.STAFF if mentor else User.Role.ADMIN
                    owner.save()
                    if mentor:
                        from apps.academy.models import MentorProfile
                        profile_data = {field: value for field, value in (invitation.profile_data.items() if invitation else []) if field in MENTOR_FIELDS}
                        profile_data['mentor_type'] = profile_data.get('mentor_type') or 'industry'
                        profile = MentorProfile.objects.create(user=owner, expertise=initial.get('expertise', ''), biography=initial.get('biography', ''), industries=initial.get('industries', ''), **profile_data)
                        if invitation:
                            from apps.academy.models import MentorInvitation
                            from django.utils import timezone
                            locked_invitation = MentorInvitation.objects.select_for_update().get(pk=invitation.pk)
                            if locked_invitation.status != 'accepted' or locked_invitation.expires_at <= timezone.now():
                                raise IntegrityError('Invitation is no longer valid')
                            locked_invitation.status = 'registered'
                            locked_invitation.mentor = profile
                            locked_invitation.save(update_fields=['status', 'mentor'])
                        from .models import MentorIdentity
                        MentorIdentity.objects.create(user=owner,email=owner.email.strip().casefold())
                    from .verification import request_verification, verification_origin
                    request_verification(owner,origin=verification_origin(request))
        except IntegrityError:
            form.add_error(None, 'That mentor email is already registered. Use mentor sign-in or password reset.' if mentor else 'The account could not be created. Please try again.')
        else:
            if invitation:
                request.session.pop('mentor_invitation_token', None)
            request.session['verification_user_id'] = owner.pk
            messages.info(request, 'Check your inbox to verify your email before signing in.')
            return redirect('accounts:mentor_verification_required' if mentor else 'accounts:verification_required')
    return render(request, 'accounts/register.html', {'form': form, 'mentor_registration': mentor, 'mentor_invitation': invitation})


@login_required
def company_users_view(request):
    require_company_admin(request.user)
    form = CompanyUserCreationForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        from django.utils import timezone
        from datetime import timedelta
        from .models import EmployeeInvitation
        from .invitations import issue_invitation
        from .verification import verification_origin
        with transaction.atomic():
            # Serialise duplicate email/username invitations within this company.
            Company.objects.select_for_update().get(pk=request.company.pk)
            if EmployeeInvitation.objects.filter(created_at__gte=timezone.now()-timedelta(hours=1)).count() >= 30:
                form.add_error(None, 'This company has reached its hourly invitation limit. Please try later.')
            elif User.objects.filter(email__iexact=form.cleaned_data['email']).exists() or User.objects.filter(username__iexact=form.cleaned_data['username']).exists():
                form.add_error(None, 'That email or username already has an account in your company.')
            else:
                user = form.save(commit=False)
                user.company = request.company
                user.invitation_pending = True
                user.set_unusable_password()
                user.save()
                issue_invitation(user, inviter=request.user, origin=verification_origin(request))
                messages.success(request, 'Invitation queued. The employee must accept the emailed link and set their own password before signing in.')
                return redirect('accounts:company_users')
    return render(request, 'accounts/company_users.html', {'form': form, 'team': User.objects.order_by('first_name', 'username'), 'company_integrations_ui_enabled': settings.COMPANY_INTEGRATIONS_UI_ENABLED})


class CompanyPasswordResetView(PasswordResetView):
    from .forms import CompanyPasswordResetForm
    form_class = CompanyPasswordResetForm
    template_name = 'accounts/password_reset.html'
    email_template_name = 'accounts/emails/password_reset_email.txt'
    html_email_template_name = 'accounts/emails/password_reset_email.html'
    subject_template_name = 'accounts/emails/password_reset_subject.txt'
    success_url = '/accounts/password-reset/sent/'

    def form_valid(self, form):
        from .verification import resend_limited
        from django.http import HttpResponseRedirect
        if resend_limited(self.request):
            return HttpResponseRedirect(self.get_success_url())
        self.extra_email_context = {}
        if settings.PUBLIC_APP_URL:
            from urllib.parse import urlsplit
            origin = urlsplit(settings.PUBLIC_APP_URL)
            self.extra_email_context.update({'protocol':origin.scheme,'domain':origin.netloc})
        return super().form_valid(form)


class CompanyPasswordResetConfirmView(PasswordResetConfirmView):
    template_name = 'accounts/password_reset_confirm.html'
    success_url = '/accounts/password-reset/complete/'

    def dispatch(self, request, *args, **kwargs):
        from django.http import Http404
        from django.utils.http import urlsafe_base64_decode
        try:
            pk = urlsafe_base64_decode(kwargs['uidb64']).decode()
            user = User.all_companies.select_related('company').get(
                pk=pk, is_active=True, company__is_active=True, invitation_pending=False)
        except (ValueError, TypeError, OverflowError, UnicodeDecodeError, User.DoesNotExist):
            raise Http404
        with company_context(user.company):
            return super().dispatch(request, *args, **kwargs)


def logout_view(request):
    """POST-only logout for CSRF protection."""
    if request.method == 'POST':
        logout(request)
        messages.info(request, 'You have been signed out.')
    return redirect('accounts:login')


@login_required
def profile_view(request):
    form = ProfileUpdateForm(
        request.POST if request.method == 'POST' else None,
        request.FILES or None,
        instance=request.user,
    )
    from .forms import CompanyCompletionForm, MentorCompletionForm
    mentor_profile = getattr(request.user, 'mentor_profile', None)
    detail_form = None
    if mentor_profile:
        detail_form = MentorCompletionForm(request.POST if request.method == 'POST' else None, instance=mentor_profile)
    elif request.user.role in ('admin', 'dean'):
        detail_form = CompanyCompletionForm(request.POST if request.method == 'POST' else None, instance=request.company)
    if request.method == 'POST':
        valid = form.is_valid()
        if detail_form is not None:
            valid = detail_form.is_valid() and valid
        if valid:
            with transaction.atomic():
                user = form.save(commit=False)
                user.profile_completion_required = False
                user.save()
                if detail_form is not None:
                    detail_form.save()
            if not user.has_verified_access:
                from .verification import request_verification, verification_origin
                request_verification(user,origin=verification_origin(request))
                pending_id=user.pk
                logout(request)
                request.session['verification_user_id']=pending_id
                return redirect('accounts:verification_required')
            messages.success(request, 'Profile completed successfully.')
            return redirect('academy:index')
    return render(request, 'accounts/profile.html', {'form': form, 'detail_form': detail_form,
        'completion_required': request.user.profile_completion_required})



@login_required
def change_password_view(request):
    form = UJPasswordChangeForm(request.user, request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)
        messages.success(request, 'Password changed successfully.')
        return redirect('accounts:profile')

    return render(request, 'accounts/change_password.html', {'form': form})



@login_required
@require_POST
def company_user_status_view(request, pk):
    from django.shortcuts import get_object_or_404
    from rest_framework.authtoken.models import Token
    require_company_admin(request.user)
    with transaction.atomic():
        from apps.academy.permissions import is_academy_manager
        members = User.all_companies.all() if is_academy_manager(request.user) else User.objects.filter(company=request.company)
        member = get_object_or_404(members.select_for_update(), pk=pk)
        if member.pk == request.user.pk or member.is_superuser:
            messages.error(request, 'You cannot change your own access or a platform administrator account.')
        elif request.POST.get('action') in ('activate', 'deactivate'):
            member.is_active = request.POST['action'] == 'activate'
            with company_context(member.company_id):
                member.save(update_fields=['is_active', 'session_version'])
            if not member.is_active:
                Token.objects.filter(user=member).delete()
            messages.success(request, 'Account activated.' if member.is_active else 'Account deactivated.')
    return redirect('accounts:platform_users' if request.company.is_original else 'accounts:company_users')


@login_required
def platform_users_view(request):
    from django.core.exceptions import PermissionDenied
    from django.core.paginator import Paginator
    require_company_admin(request.user)
    from apps.academy.permissions import is_academy_manager
    if not is_academy_manager(request.user):
        raise PermissionDenied('Platform administrator access is required.')
    members = User.all_companies.select_related('company').order_by('company__name', 'username')
    return render(request, 'accounts/platform_users.html', {'team': Paginator(members, 50).get_page(request.GET.get('page'))})


class MentorPasswordResetView(PasswordResetView):
    from .forms import MentorPasswordResetForm
    form_class = MentorPasswordResetForm
    template_name = 'accounts/mentor_password_reset.html'
    email_template_name = 'accounts/emails/mentor_password_reset.txt'
    html_email_template_name = 'accounts/emails/mentor_password_reset.html'
    subject_template_name = 'accounts/emails/password_reset_subject.txt'
    success_url = '/accounts/mentors/password-reset/sent/'
    extra_email_context = {'company_name': 'SME Mentor Network'}

    def form_valid(self, form):
        from .verification import resend_limited
        from django.http import HttpResponseRedirect
        if resend_limited(self.request):
            return HttpResponseRedirect(self.get_success_url())
        if settings.PUBLIC_APP_URL:
            from urllib.parse import urlsplit
            origin = urlsplit(settings.PUBLIC_APP_URL)
            self.extra_email_context = {'company_name': 'SME Mentor Network',
                'protocol': origin.scheme, 'domain': origin.netloc}
        return super().form_valid(form)


class MentorPasswordResetConfirmView(PasswordResetConfirmView):
    template_name = 'accounts/password_reset_confirm.html'
    success_url = '/accounts/mentors/password-reset/complete/'
    extra_context = {'mentor_login': True}

    def dispatch(self, request, *args, **kwargs):
        from django.utils.http import urlsafe_base64_decode
        from django.http import Http404
        try:
            pk = urlsafe_base64_decode(kwargs['uidb64']).decode()
            user = User.all_companies.select_related('company').get(pk=pk,
                mentor_profile__isnull=False, is_active=True, company__is_active=True)
        except (ValueError, TypeError, OverflowError, UnicodeDecodeError, User.DoesNotExist):
            raise Http404
        with company_context(user.company):
            return super().dispatch(request, *args, **kwargs)
