"""Source recommender's MiniLM/cosine formula with configurable weights.

Distance is a separate Haversine measurement; it deliberately does not change
the source algorithm's exact, normalised location-name comparison.
"""
import math
from functools import lru_cache

from django.db import transaction
from django.db.models import F, Q
from django.core.exceptions import ValidationError

from apps.companies.models import Company
from .models import MentorProfile, MentorApproach, MentorMatchingWeights


class MatchingUnavailable(Exception):
    pass


@lru_cache(maxsize=1)
def get_model():
    try:
        from sentence_transformers import SentenceTransformer
        return SentenceTransformer('all-MiniLM-L6-v2', local_files_only=True)
    except Exception as exc:
        raise MatchingUnavailable('Semantic matching is unavailable. Install requirements-rag.txt and run python manage.py setup_mentor_matching to cache all-MiniLM-L6-v2.') from exc


def normalise_text(text):
    value = ' '.join((text or '').lower().split())
    return '' if value in ('none', 'null') else value


def semantic_similarity(text1, text2):
    first, second = normalise_text(text1), normalise_text(text2)
    if not first or not second:
        return 0.0
    if first == second:
        return 1.0
    model = get_model()
    try:
        from sklearn.metrics.pairwise import cosine_similarity
        embeddings = model.encode([first, second])
        score = cosine_similarity([embeddings[0]], [embeddings[1]])[0][0]
    except Exception as exc:
        raise MatchingUnavailable('Semantic similarity could not be calculated. Please try again later.') from exc
    return max(0.0, min(1.0, float(score)))


def location_similarity(first, second):
    first, second = normalise_text(first), normalise_text(second)
    return float(bool(first and second and first == second))


def distance_km(first, second):
    values = (first.latitude, first.longitude, second.latitude, second.longitude)
    if any(value is None for value in values):
        return None
    lat1, lon1, lat2, lon2 = map(math.radians, values)
    hav = math.sin((lat2-lat1)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
    return round(6371.0088 * 2 * math.asin(math.sqrt(min(1, max(0, hav)))), 2)


def calculate_compatibility(mentor, sme, weights=None):
    weights = weights or MentorMatchingWeights.objects.filter(pk=1).first() or MentorMatchingWeights()
    sector_text = mentor.industry_sector if mentor.mentor_type == 'industry' else mentor.academic_discipline
    # Legacy CRM profiles retain useful matching data until they are updated.
    if not sector_text and mentor.mentor_type == 'industry':
        sector_text = mentor.industries
    sector = semantic_similarity(sector_text, sme.industry)
    expertise = semantic_similarity(mentor.technical_expertise or mentor.expertise, sme.interests)
    location = location_similarity(mentor.location, sme.location)
    score = round(100 * (sector*weights.sector + expertise*weights.expertise + location*weights.location), 2)
    label = 'Industry sector' if mentor.mentor_type == 'industry' else 'Academic discipline'
    reason = f'{label} similarity: {sector*100:.2f}%. Expertise and interests similarity: {expertise*100:.2f}%. Location similarity: {location*100:.2f}%.'
    return {'mentor': mentor, 'score': score, 'reason': reason, 'distance_km': distance_km(mentor, sme)}


def available_mentors():
    return MentorProfile.objects.filter(
        is_active=True, is_approved=True, is_available=True,
        user__is_active=True, user__company__is_active=True,
        user__email_verified_at__isnull=False, user__verified_email__iexact=F('user__email'),
        mentor_type__in=['academic', 'industry'],
    ).exclude(approaches__status='assigned').select_related('user', 'user__company').order_by('pk')


def ranking_key(result):
    return (-result['score'], result['mentor'].pk)


def recommend_mentors(sme, max_distance=None, nearest=False):
    weights = MentorMatchingWeights.objects.filter(pk=1).first() or MentorMatchingWeights()
    results = []
    for mentor in available_mentors():
        distance = distance_km(mentor, sme)
        if max_distance is not None and (distance is None or distance > max_distance):
            continue
        results.append(calculate_compatibility(mentor, sme, weights))
    results.sort(key=ranking_key)
    # The source returns up to three from each mentor category.
    selected = []
    for kind in ('academic', 'industry'):
        selected.extend([result for result in results if result['mentor'].mentor_type == kind][:3])
    selected.sort(key=ranking_key)
    if nearest:
        selected.sort(key=distance_key)
    return selected


def distance_key(result):
    return (result['distance_km'] is None, result['distance_km'] or 0, -result['score'], result['mentor'].pk)


@transaction.atomic
def approach_mentor(company, mentor_id, user):
    Company.objects.select_for_update().get(pk=company.pk)
    mentor = MentorProfile.objects.select_for_update().get(pk=mentor_id)
    if MentorApproach.objects.filter(company=company, status='assigned').exists():
        raise ValidationError('Your SME already has an assigned mentor.')
    existing = MentorApproach.objects.filter(company=company, mentor=mentor).first()
    if existing:
        return existing
    if not available_mentors().filter(pk=mentor.pk).exists():
        raise ValidationError('This mentor is no longer available.')
    result = calculate_compatibility(mentor, company)
    approach = MentorApproach.objects.create(company=company, mentor=mentor, requested_by=user, score=result['score'], reason=result['reason'])
    notify_approach(approach)
    return approach


@transaction.atomic
def respond_approach(approach_id, mentor_user, accept):
    approach = MentorApproach.objects.select_related('company', 'mentor__user', 'requested_by').get(pk=approach_id)
    Company.objects.select_for_update().get(pk=approach.company_id)
    MentorProfile.objects.select_for_update().get(pk=approach.mentor_id)
    approach.refresh_from_db()
    if approach.mentor.user_id != mentor_user.pk:
        raise ValidationError('Only this mentor may respond.')
    if approach.status != 'pending':
        raise ValidationError('This approach has already been answered.')
    if accept and (MentorApproach.objects.filter(Q(company_id=approach.company_id) | Q(mentor_id=approach.mentor_id), status='assigned').exists() or not available_mentors().filter(pk=approach.mentor_id).exists()):
        raise ValidationError('The mentor or SME is no longer available.')
    approach.status = 'approved' if accept else 'rejected'
    approach.save(update_fields=['status', 'updated_at'])
    notify_approach(approach)
    return approach


@transaction.atomic
def select_mentor(approach_id, company):
    Company.objects.select_for_update().get(pk=company.pk)
    approach = MentorApproach.objects.select_for_update().select_related('company', 'mentor__user', 'requested_by').get(pk=approach_id, company=company)
    MentorProfile.objects.select_for_update().get(pk=approach.mentor_id)
    if approach.status != 'approved':
        raise ValidationError('Select a mentor who has accepted your approach.')
    if MentorApproach.objects.filter(Q(company=company) | Q(mentor_id=approach.mentor_id), status='assigned').exists():
        raise ValidationError('The SME or mentor already has an assignment.')
    if not available_mentors().filter(pk=approach.mentor_id).exists():
        raise ValidationError('This mentor is no longer available.')
    approach.status = 'assigned'
    approach.save(update_fields=['status', 'updated_at'])
    notify_approach(approach)
    others = MentorApproach.objects.select_for_update().filter(Q(company=company) | Q(mentor_id=approach.mentor_id), status__in=['pending', 'approved']).exclude(pk=approach.pk).select_related('company', 'mentor__user', 'requested_by')
    for other in others:
        other.status = 'not_selected'
        other.save(update_fields=['status', 'updated_at'])
        notify_approach(other)
    return approach


def notify_approach(approach):
    from django.conf import settings
    from django.core import signing
    from django.urls import reverse
    from apps.companies.notifications import queue_notification
    origin = settings.PUBLIC_APP_URL.rstrip('/')
    details = [('SME', approach.company.name), ('Mentor', str(approach.mentor)), ('Status', approach.get_status_display())]
    if approach.status == 'assigned':
        details.append(('Assignment', 'Your SME and mentor are now tied to each other.'))
    elif approach.status == 'not_selected':
        details.append(('Selection', 'Another mentorship assignment was confirmed; this approach is closed.'))
    for role, user in [('mentor', approach.mentor.user), ('sme', approach.requested_by)]:
        data = {'details': details, 'action_url': origin + reverse('academy:mentor_matching')}
        if role == 'mentor' and approach.status == 'pending':
            token = signing.dumps({'approach': approach.pk, 'mentor': user.pk}, salt='mentor-approach')
            url = origin + reverse('accounts:mentor_approach_response', args=[token])
            data.update(action_url=url+'?decision=accept', action_label='Accept approach', secondary_url=url+'?decision=reject', secondary_label='Reject approach')
        queue_notification(company=approach.company, recipient=user.email, kind='mentor_matching', data=data, event_key=f'mentor-approach:{approach.pk}:{approach.status}:{role}')
