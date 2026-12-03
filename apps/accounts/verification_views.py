from django import forms
from django.contrib import messages
from django.contrib.auth import logout
from django.shortcuts import render,redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods,require_POST
from .models import User
from .verification import (find_challenge,valid_challenge,confirm_verification,
                           request_verification,verification_origin,resend_limited,masked_email)


class ResendVerificationForm(forms.Form):
    email = forms.EmailField()

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        for field in self.fields.values(): field.widget.attrs['class']='form-control'


@never_cache
@require_http_methods(['GET','POST'])
def verification_required(request, mentor=False):
    user = None
    if request.user.is_authenticated:
        user = request.user
        if user.has_verified_access:
            return redirect('academy:index')
        request.session['verification_user_id']=user.pk
        logout(request)
        request.session['verification_user_id']=user.pk
    user = user or User.all_companies.select_related('company').filter(pk=request.session.get('verification_user_id'),is_active=True,company__is_active=True).first()
    if user and hasattr(user, 'mentor_profile') and not mentor:
        return redirect('accounts:mentor_verification_required')
    initial = {}  # Show only the masked hint until the address is entered again.
    form = (MentorResendVerificationForm if mentor else ResendVerificationForm)(request.POST if request.method=='POST' else None,initial=initial)
    if request.method=='POST' and form.is_valid():
        if not resend_limited(request):
            if mentor:
                matches = list(User.all_companies.select_related('company').filter(
                    mentor_profile__isnull=False, email__iexact=form.cleaned_data['email'],
                    is_active=True, company__is_active=True)[:2])
                accounts = matches if len(matches) == 1 else []
            else:
                accounts = User.all_companies.select_related('company').filter(
                    email__iexact=form.cleaned_data['email'],is_active=True,company__is_active=True,
                    invitation_pending=False)
            for account in accounts:
                request_verification(account,origin=verification_origin(request))
        messages.info(request,'If an eligible account matches, a verification email will be sent. Please check your inbox and spam folder. Resends are limited.')
        return redirect('accounts:mentor_verification_required' if mentor else 'accounts:verification_required')
    return render(request,'accounts/verification_required.html',{'form':form,'email_hint':masked_email(user.email) if user else '',
        'mentor_login': mentor, 'invitation_pending': bool(user and user.invitation_pending)})


@never_cache
@require_http_methods(['GET','POST'])
def verify_email(request,token):
    challenge=find_challenge(token)
    state='confirm' if valid_challenge(challenge) else 'invalid'
    if request.method=='POST':
        state='verified' if confirm_verification(token) else 'invalid'
        if state=='verified':
            request.session.pop('verification_user_id',None)
    response=render(request,'accounts/verify_email.html',{'state':state,'company':challenge.user.company if challenge else None, 'mentor_login': bool(challenge and hasattr(challenge.user, 'mentor_profile'))})
    # Chrome needs a same-origin referrer to retain Origin on the confirmation POST.
    # Cross-origin destinations still receive no referrer containing the token.
    response['Referrer-Policy']='same-origin'
    return response


class MentorResendVerificationForm(forms.Form):
    email = forms.EmailField(widget=forms.EmailInput(attrs={'class':'form-control'}))
