"""Shared filtering for the HTML directory and REST API."""
from django.db.models import Q, Exists, OuterRef
from django.utils import timezone
from .models import FundingOpportunity, FundingOpportunityView


def opportunities_for_user(user, params):
    viewed = FundingOpportunityView.objects.filter(user_id=user.pk, opportunity_id=OuterRef('pk'))
    queryset = funding_queryset(params).annotate(is_unseen=~Exists(viewed))
    return queryset.filter(is_unseen=True) if params.get('unseen') == '1' else queryset


def unseen_opportunities(user):
    return opportunities_for_user(user, {'unseen': '1'}).order_by('-created_at', '-pk')


def funding_queryset(params):
    queryset = FundingOpportunity.objects.filter(is_published=True).select_related('category')
    for parameter, field in [('country', 'country__iexact'), ('type', 'funding_type'), ('source', 'source_key'), ('category', 'category__slug')]:
        if params.get(parameter):
            queryset = queryset.filter(**{field: params[parameter]})
    if term := params.get('q', '').strip():
        queryset = queryset.filter(Q(title__icontains=term) | Q(provider__icontains=term) | Q(description__icontains=term) | Q(eligibility__icontains=term))
    # JSONField containment is unsupported on SQLite; quoted exact tags work on
    # both SQLite and PostgreSQL for the controlled discovery-tag vocabulary.
    if audience := params.get('audience'):
        if audience in ('university', 'entrepreneur', 'sme', 'nonprofit', 'individual'):
            queryset = queryset.filter(audiences__icontains=f'"{audience}"')
    today = timezone.localdate()
    expired = Q(closes_on__lt=today) | Q(source_status__in=['closed', 'withdrawn'])
    upcoming = Q(opens_on__gt=today) | Q(source_status='upcoming')
    status = params.get('status', 'available')
    if status == 'available':
        queryset = queryset.exclude(expired)
    elif status == 'open':
        queryset = queryset.filter(source_status='open').exclude(expired | Q(opens_on__gt=today))
    elif status == 'upcoming':
        queryset = queryset.filter(upcoming).exclude(expired)
    elif status == 'closed':
        queryset = queryset.filter(expired)
    elif status == 'unknown':
        queryset = queryset.filter(source_status='unknown').exclude(expired | Q(opens_on__gt=today))
    return queryset.order_by('-last_seen_at', 'closes_on', 'title', 'pk')
