from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm, UserCreationForm, PasswordResetForm
from apps.companies.models import Company
from apps.companies.tenancy import company_context
from .models import User
from apps.academy.matching_forms import SMEMatchingFields, MentorMatchingFields, SME_FIELDS, MENTOR_FIELDS


class LoginForm(AuthenticationForm):
    """Styled login form with UJ accessibility attributes."""

    error_messages = {
        'invalid_login': 'Check your email address and password.',
        'inactive': 'This account is inactive.',
    }

    # Accept old bookmarked/integrated clients without requiring a public code.
    company = forms.SlugField(max_length=60, required=False, widget=forms.HiddenInput)

    def clean(self):
        code = self.cleaned_data.get('company', '').lower()
        if not code:
            forms.EmailField().clean(self.cleaned_data.get('username', ''))
            self.request.email_login = True
            return super().clean()
        company = Company.objects.filter(slug=code).first()
        if not company:
            User().set_password(self.cleaned_data.get('password', ''))
            raise forms.ValidationError('Check your email address and password.')
        self.request.login_company = company
        with company_context(company):
            return super().clean()

    username = forms.CharField(
        label='Email address',
        widget=forms.EmailInput(attrs={
            'class': 'form-control',
            'placeholder': 'Email address',
            'autofocus': True,
            'autocomplete': 'username',
            'aria-label': 'Email address',
        })
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Password',
            'autocomplete': 'current-password',
            'aria-label': 'Password',
        })
    )


class ProfileUpdateForm(forms.ModelForm):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['email'].required=True
        self.fields['first_name'].required=True
        self.fields['last_name'].required=True

    def clean_email(self):
        email = self.cleaned_data['email'].strip()
        if hasattr(self.instance, 'mentor_profile') and User.all_companies.filter(
                mentor_profile__isnull=False, email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('A mentor account already uses this email.')
        return email

    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'email', 'phone', 'job_title', 'avatar']
        widgets = {
            'first_name':  forms.TextInput(attrs={'class': 'form-control'}),
            'last_name':   forms.TextInput(attrs={'class': 'form-control'}),
            'email':       forms.EmailInput(attrs={'class': 'form-control'}),
            'phone':       forms.TextInput(attrs={'class': 'form-control'}),
            'job_title':   forms.TextInput(attrs={'class': 'form-control'}),
        }


class UJPasswordChangeForm(PasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'


class CompanyRegistrationForm(UserCreationForm):
    email = forms.EmailField(label='Email address')

    class Meta:
        model = User
        fields = ['username', 'email', 'password1', 'password2']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'


class CompanyUserCreationForm(forms.ModelForm):
    """The administrator chooses identity and role; only the recipient sets a password."""
    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'email', 'username', 'role']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['email'].required = True
        self.fields['role'].initial = User.Role.STAFF
        self.fields['role'].label = 'Company role'
        self.fields['role'].help_text = 'Choose carefully: Administrators and CEOs can manage team access; Directors can access financial tools. Ordinary business roles do not grant platform privileges. In the original platform workspace, Admin/CEO roles also carry platform-management access.'
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'

    def clean_username(self):
        username = self.cleaned_data['username']
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError('That username is already in use in your company.')
        return username

    def clean_email(self):
        email = self.cleaned_data['email'].strip()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('That email already has an account in your company. Manage the existing account instead.')
        return email


class MentorRegistrationForm(CompanyRegistrationForm):
    def clean_email(self):
        email = self.cleaned_data['email'].strip().casefold()
        if User.all_companies.filter(mentor_profile__isnull=False, email__iexact=email).exists():
            raise forms.ValidationError('A mentor account already uses this email. Use mentor sign-in or password reset.')
        return email


class MentorLoginForm(AuthenticationForm):
    username=forms.EmailField(label='Mentor email',widget=forms.EmailInput(attrs={'class':'form-control','autocomplete':'email'}))
    password=forms.CharField(widget=forms.PasswordInput(attrs={'class':'form-control','autocomplete':'current-password'}))

    def clean(self):
        self.request.mentor_login=True
        return super().clean()


class CompanyPasswordResetForm(PasswordResetForm):
    def get_users(self, email):
        return (user for user in User.all_companies.filter(
            email__iexact=email.strip(), is_active=True, company__is_active=True,
            invitation_pending=False).select_related('company') if user.has_usable_password())

    def send_mail(self, subject_template_name, email_template_name, context,
                  from_email, to_email, html_email_template_name=None):
        from apps.companies.emailing import company_sender
        company = context['user'].company
        context = {**context, 'company_name': company.name}
        from django.conf import settings
        if settings.EMAIL_DELIVERY_ASYNC:
            from datetime import timedelta
            from uuid import uuid4
            from django.template.loader import render_to_string
            from django.utils import timezone
            from apps.companies.models import EmailNotification
            # The worker handles SMTP and retries; reset requests return promptly.
            # Store the rendered token once, so a retry sends the same valid link.
            EmailNotification.all_companies.create(
                company=company, kind='password_reset', recipient=to_email,
                event_key=f'password-reset:{context["user"].pk}:{uuid4()}',
                subject=''.join(render_to_string(subject_template_name, context).splitlines()),
                text_body=render_to_string(email_template_name, context),
                html_body=render_to_string(html_email_template_name, context) if html_email_template_name else '',
                expires_at=timezone.now() + timedelta(seconds=settings.PASSWORD_RESET_TIMEOUT),
            )
            return
        return super().send_mail(subject_template_name, email_template_name, context,
                                 company_sender(company), to_email, html_email_template_name)


class MentorPasswordResetForm(CompanyPasswordResetForm):
    def get_users(self, email):
        # An ambiguous legacy email must never reset multiple mentor accounts.
        users = list(User.all_companies.filter(email__iexact=email.strip(),
            mentor_profile__isnull=False, is_active=True, company__is_active=True)[:2])
        return [user for user in users if user.has_usable_password()] if len(users) == 1 else []


class CompanyCompletionForm(SMEMatchingFields, forms.ModelForm):
    class Meta:
        model = Company
        fields = ['name'] + SME_FIELDS

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for key in ('name', 'industry', 'years_of_operation', 'interests', 'location'):
            self.fields[key].required = True
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'


class MentorCompletionForm(MentorMatchingFields, forms.ModelForm):
    class Meta:
        from apps.academy.models import MentorProfile
        model = MentorProfile
        fields = ['expertise', 'industries', 'biography'] + MENTOR_FIELDS + ['is_available']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        required = ['expertise', 'biography', 'mentor_type', 'experience', 'years_of_experience', 'technical_expertise', 'location']
        mentor_type = self.data.get('mentor_type') if self.is_bound else self.instance.mentor_type
        required.append('academic_discipline' if mentor_type == 'academic' else 'industry_sector')
        for key in required:
            self.fields[key].required = True
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'
