"""Shared mentor slots; every reservation is still owned by its learner company."""
from datetime import timedelta
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone
from .models import MentorProfile, MentorAvailability, MentorshipBooking

ACTIVE = ['requested', 'accepted']


def overlapping_bookings(mentor_id, starts, ends):
    # Earlier time-only bookings retain their reservations (one-hour legacy window).
    return MentorshipBooking.all_companies.filter(mentor_id=mentor_id, status__in=ACTIVE).filter(
        Q(slot__starts_at__lt=ends, slot__ends_at__gt=starts) |
        Q(slot__isnull=True, requested_for__lt=ends, requested_for__gt=starts-timedelta(hours=1)))


def free_slots(mentor):
    busy = MentorshipBooking.all_companies.filter(mentor_id=OuterRef('mentor_id'),status__in=ACTIVE).filter(
        Q(slot__starts_at__lt=OuterRef('ends_at'),slot__ends_at__gt=OuterRef('starts_at')) |
        Q(slot__isnull=True,requested_for__lt=OuterRef('ends_at'),
          requested_for__gt=OuterRef('starts_at')-timedelta(hours=1)))
    return MentorAvailability.objects.filter(mentor=mentor,is_published=True,starts_at__gt=timezone.now()).annotate(
        reserved=Exists(busy)).filter(reserved=False)


def publish_slot(mentor, starts, ends):
    now = timezone.now()
    if starts <= now or starts > now+timedelta(days=365):
        raise ValidationError('Choose a future date within the next year.')
    if not timedelta(minutes=15) <= ends-starts <= timedelta(hours=4):
        raise ValidationError('A slot must last between 15 minutes and 4 hours.')
    with transaction.atomic():
        MentorProfile.objects.select_for_update().get(pk=mentor.pk)
        existing = MentorAvailability.objects.filter(mentor=mentor,starts_at=starts).first()
        if existing and existing.is_published:
            raise ValidationError('A slot is already published at that time.')
        if MentorAvailability.objects.filter(mentor=mentor,is_published=True,
                starts_at__lt=ends,ends_at__gt=starts).exists():
            raise ValidationError('This overlaps another published slot.')
        if overlapping_bookings(mentor.pk,starts,ends).exists():
            raise ValidationError('This overlaps a reserved session. Resolve the booking first.')
        if existing:
            # Keep previous booking times immutable, even after cancellation.
            if existing.ends_at != ends and MentorshipBooking.all_companies.filter(slot=existing).exists():
                raise ValidationError('This start time has booking history. Choose a different start time or its original duration.')
            existing.ends_at=ends
            existing.is_published=True
            existing.save(update_fields=['ends_at','is_published'])
            return existing
        return MentorAvailability.objects.create(mentor=mentor,starts_at=starts,ends_at=ends)


def withdraw_slot(mentor, slot_id):
    with transaction.atomic():
        MentorProfile.objects.select_for_update().get(pk=mentor.pk)
        slot = MentorAvailability.objects.filter(pk=slot_id,mentor=mentor).first()
        if not slot:
            raise ValidationError('That slot does not belong to your calendar.')
        if overlapping_bookings(mentor.pk,slot.starts_at,slot.ends_at).exists():
            raise ValidationError('This slot is reserved. Decline or cancel its booking before withdrawing it.')
        slot.is_published=False
        slot.save(update_fields=['is_published'])
