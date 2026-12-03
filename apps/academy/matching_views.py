import csv
import io
import math

from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction, IntegrityError, OperationalError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.accounts.models import User
from apps.accounts.verification import verification_origin
from apps.companies.models import Company
from apps.companies.notifications import queue_notification
from .permissions import is_academy_manager
from .models import MentorProfile, MentorApproach, MentorInvitation
from .matching import recommend_mentors, available_mentors, approach_mentor, respond_approach, select_mentor, MatchingUnavailable, distance_km
from .matching_forms import SMEProfileForm, MentorMatchingProfileForm, InviteMentorForm
from .mentor_invitations import invite_mentor


def company_for(request):
    if is_academy_manager(request.user) and request.GET.get('company'):
        return get_object_or_404(Company, pk=request.GET['company'], is_active=True)
    return request.company


def can_edit_sme(request, company):
    return is_academy_manager(request.user) or (request.user.company_id == company.pk and request.user.role in ('admin', 'dean'))


def mentor_shell(request):
    """Reuse the existing sidebar and shell styles on the mentor pages."""
    icon = 'M8 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6M2 21v-4a6 4 0 0 1 12 0v4M17 6h5v8h-3l-2 3z'
    items = [
        {'label': 'Mentorship', 'url': reverse('academy:mentor_matching'), 'svg_path': icon, 'is_active': request.resolver_match.url_name == 'mentor_matching'},
        {'label': 'Bookings & conversations', 'url': reverse('academy:index')+'#mentorship', 'svg_path': icon},
    ]
    own_mentor = MentorProfile.objects.filter(user=request.user).first()
    if own_mentor:
        items.extend([
            {'label': 'My mentor profile', 'url': reverse('academy:mentor_matching_profile', args=[own_mentor.pk]), 'svg_path': icon},
            {'label': 'My availability', 'url': reverse('academy:mentor_calendar'), 'svg_path': icon},
        ])
    else:
        items.append({'label': 'SME matching profile', 'url': reverse('academy:sme_matching_profile'), 'svg_path': icon})
    return {'use_crm_shell': True, 'tool_sidebar_title': 'Mentorship', 'tool_navigation': [{'key': 'mentorship', 'label': 'Mentorship', 'items': items}]}


@login_required
@require_http_methods(['GET', 'POST'])
def mentor_matching(request):
    manager = is_academy_manager(request.user)
    company = company_for(request)
    own_mentor = MentorProfile.objects.filter(user=request.user).first()
    invite_form = InviteMentorForm()
    if request.method == 'POST':
        action = request.POST.get('action')
        try:
            if action == 'weights':
                raise PermissionDenied('Matching configuration is managed in backend administration.')
            elif action == 'invite':
                if not manager:
                    raise PermissionDenied
                invite_form = InviteMentorForm(request.POST)
                if invite_form.is_valid():
                    invite_mentor(invite_form.cleaned_data, request.user, verification_origin(request))
                    messages.success(request, 'Mentor invitation queued for email delivery.')
                    return redirect(request.get_full_path())
            elif action == 'import':
                if not manager:
                    raise PermissionDenied
                uploaded = request.FILES.get('mentors_csv')
                if not uploaded or uploaded.size > 2*1024*1024:
                    raise ValidationError('Upload a UTF-8 CSV up to 2 MB.')
                reader = csv.DictReader(io.StringIO(uploaded.read().decode('utf-8-sig')))
                rows = list(reader)
                if not 1 <= len(rows) <= 500:
                    raise ValidationError('Upload between 1 and 500 mentors.')
                forms = []
                seen = set()
                for number, row in enumerate(rows, 2):
                    form = InviteMentorForm(row)
                    if not form.is_valid():
                        raise ValidationError(f'CSV row {number}: {form.errors.as_text()}')
                    if form.cleaned_data['email'] in seen:
                        raise ValidationError(f'CSV row {number}: duplicate email.')
                    seen.add(form.cleaned_data['email'])
                    forms.append(form)
                with transaction.atomic():
                    for form in forms:
                        invite_mentor(form.cleaned_data, request.user, verification_origin(request))
                messages.success(request, f'{len(forms)} mentor invitations queued.')
                return redirect(request.get_full_path())
            elif action == 'approve_profile':
                if not manager:
                    raise PermissionDenied
                mentor = get_object_or_404(MentorProfile, pk=request.POST.get('mentor'))
                mentor.is_approved = True
                mentor.is_active = True
                mentor.save(update_fields=['is_approved', 'is_active'])
                messages.success(request, 'Mentor profile approved and published. Email verification is still required.')
                return redirect(request.get_full_path())
            elif action in ('approach', 'select'):
                if not can_edit_sme(request, company) or (own_mentor and not manager):
                    raise PermissionDenied
                if action == 'approach':
                    # For admin suggestions, notify the SME administrator too.
                    recipient = request.user
                    if manager and company.pk != request.company.pk:
                        recipient = User.all_companies.filter(company=company, role='admin', is_active=True).order_by('pk').first()
                        if not recipient:
                            raise ValidationError('This SME needs an active administrator before a mentor can be suggested.')
                    approach_mentor(company, int(request.POST['mentor']), recipient)
                    messages.success(request, 'Approach sent. The mentor can accept or reject it.')
                else:
                    get_object_or_404(MentorApproach, pk=request.POST.get('approach'), company=company)
                    select_mentor(int(request.POST['approach']), company)
                    messages.success(request, 'Mentor assigned. Other open approaches have been closed and notifications queued.')
                return redirect(request.get_full_path())
            elif action in ('accept', 'reject'):
                get_object_or_404(MentorApproach, pk=request.POST.get('approach'), mentor__user=request.user)
                respond_approach(int(request.POST['approach']), request.user, action == 'accept')
                messages.success(request, 'Your response has been saved.')
                return redirect(request.get_full_path())
            else:
                raise ValidationError('Choose a supported action.')
        except (ValidationError, MatchingUnavailable) as exc:
            messages.error(request, ' '.join(exc.messages) if isinstance(exc, ValidationError) else str(exc))
        except (ValueError, KeyError, UnicodeDecodeError, csv.Error):
            messages.error(request, 'Check the submitted values or CSV format.')
        except (IntegrityError, OperationalError):
            messages.error(request, 'A concurrent update changed availability. Refresh and try again.')
        except MentorProfile.DoesNotExist:
            messages.error(request, 'This mentor is no longer available.')
    approaches = MentorApproach.objects.filter(company=company).select_related('mentor__user').order_by('-created_at')
    assigned = approaches.filter(status='assigned').first()
    results, error = [], ''
    maximum = request.GET.get('distance', '').strip()
    try:
        radius = float(maximum) if maximum else None
        if radius is not None and (not math.isfinite(radius) or radius < 0):
            raise ValueError
        if not assigned and (not own_mentor or manager):
            results = recommend_mentors(company, max_distance=radius, nearest=request.GET.get('sort') == 'distance')
            requested = set(approaches.values_list('mentor_id', flat=True))
            for result in results:
                result['approached'] = result['mentor'].pk in requested
    except ValueError:
        error = 'Enter a valid distance of zero or more kilometres.'
    except MatchingUnavailable:
        error = 'Semantic recommendations are temporarily unavailable. You can still view mentor profiles and existing approaches. Contact your administrator.'
    inbox = MentorApproach.objects.filter(mentor=own_mentor).select_related('company').order_by('-created_at') if own_mentor else []
    return render(request, 'academy/mentor_matching.html', {
        **mentor_shell(request),
        'manager': manager, 'matching_company': company, 'own_mentor': own_mentor, 'results': results,
        'approaches': approaches if not own_mentor or manager else [], 'inbox': inbox, 'assigned': assigned,
        'can_edit_sme': can_edit_sme(request, company) and (not own_mentor or manager),
        'invite_form': invite_form, 'matching_error': error,
        'distance': maximum, 'sort': request.GET.get('sort', ''),
        'companies': Company.objects.filter(is_active=True).exclude(slug__startswith='mentor-').order_by('name') if manager else [],
        'invitations': MentorInvitation.objects.order_by('-created_at')[:100] if manager else [],
        'pending_profiles': MentorProfile.objects.filter(is_approved=False).select_related('user') if manager else [],
        'directory': available_mentors() if error else [],
    })


@login_required
@require_http_methods(['GET', 'POST'])
def matching_profile(request, pk=None):
    if pk is not None:
        mentor = get_object_or_404(MentorProfile.objects.select_related('user'), pk=pk)
        if mentor.user_id != request.user.pk and not is_academy_manager(request.user) and not available_mentors().filter(pk=pk).exists() and not MentorApproach.objects.filter(company=request.company, mentor=mentor).exists():
            raise PermissionDenied
        editable = mentor.user_id == request.user.pk or is_academy_manager(request.user)
        form = MentorMatchingProfileForm(request.POST if request.method == 'POST' else None, instance=mentor)
        title = str(mentor)
    else:
        company = company_for(request)
        mentor = None
        editable = can_edit_sme(request, company)
        form = SMEProfileForm(request.POST if request.method == 'POST' else None, instance=company)
        title = company.name + ' — mentoring profile'
    if request.method == 'POST':
        if not editable:
            raise PermissionDenied
        if form.is_valid():
            form.save()
            messages.success(request, 'Matching profile updated.')
            return redirect(request.get_full_path())
    return render(request, 'academy/matching_profile.html', {**mentor_shell(request), 'form': form, 'profile_title': title, 'editable': editable, 'mentor': mentor})


@never_cache
@require_http_methods(['GET', 'POST'])
def invitation_response(request, token):
    invitation = get_object_or_404(MentorInvitation, token=token)
    expired = invitation.expires_at <= timezone.now()
    if request.method == 'POST' and not expired:
        decision = request.POST.get('decision')
        with transaction.atomic():
            invitation = MentorInvitation.objects.select_for_update().get(pk=invitation.pk)
            if invitation.status == 'pending' and decision in ('accept', 'reject'):
                invitation.status = 'accepted' if decision == 'accept' else 'rejected'
                invitation.save(update_fields=['status'])
                if decision == 'reject':
                    messages.success(request, 'Invitation declined. Your response has been saved.')
                queue_notification(company=invitation.invited_by.company, recipient=invitation.invited_by.email,
                    kind='mentor_matching', data={'details': [('Mentor invitation', invitation.name), ('Email', invitation.email), ('Status', invitation.get_status_display())]},
                    event_key=f'mentor-invitation-response:{invitation.pk}:{invitation.status}')
            if invitation.status == 'accepted' and decision in ('accept', 'continue_signup'):
                if decision == 'continue_signup' and request.user.is_authenticated:
                    logout(request)
                request.session['mentor_invitation_token'] = str(invitation.token)
                messages.success(request, 'Invitation accepted. Continue to mentor signup.' if request.user.is_authenticated else 'Invitation accepted. Complete your mentor signup below.')
                return redirect('accounts:mentor_register')
    return render(request, 'accounts/mentor_response.html', {'invitation': invitation, 'expired': expired, 'decision': request.GET.get('decision', 'accept')})


@never_cache
@require_http_methods(['GET', 'POST'])
def approach_response(request, token):
    try:
        data = signing.loads(token, salt='mentor-approach', max_age=14*24*60*60)
    except signing.BadSignature:
        return render(request, 'accounts/mentor_response.html', {'expired': True}, status=400)
    approach = get_object_or_404(MentorApproach.objects.select_related('mentor__user', 'company'), pk=data.get('approach'), mentor__user_id=data.get('mentor'))
    if request.method == 'POST':
        try:
            if request.POST.get('decision') not in ('accept', 'reject'):
                raise ValidationError('Choose accept or reject.')
            respond_approach(approach.pk, approach.mentor.user, request.POST['decision'] == 'accept')
            approach.refresh_from_db()
        except ValidationError as exc:
            messages.error(request, ' '.join(exc.messages))
        except (IntegrityError, OperationalError):
            messages.error(request, 'Availability changed. Please refresh and try again.')
    return render(request, 'accounts/mentor_response.html', {'approach': approach, 'decision': request.GET.get('decision', 'accept')})
