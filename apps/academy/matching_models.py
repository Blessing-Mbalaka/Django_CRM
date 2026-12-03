"""Mentor matching and invitation records, independent of session bookings."""
import uuid

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.conf import settings


class MentorMatchingWeights(models.Model):
    # A singleton so all SMEs use the same administrator-selected weights.
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    sector = models.FloatField(default=0.4, validators=[MinValueValidator(0), MaxValueValidator(1)])
    expertise = models.FloatField(default=0.4, validators=[MinValueValidator(0), MaxValueValidator(1)])
    location = models.FloatField(default=0.2, validators=[MinValueValidator(0), MaxValueValidator(1)])

    def clean(self):
        super().clean()
        if abs(self.sector + self.expertise + self.location - 1) > 0.000001:
            raise ValidationError('The three weights must add up to 1 (100%).')

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name='mentor_weights_singleton')]


class MentorApproach(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending mentor response'
        APPROVED = 'approved', 'Accepted by mentor; awaiting SME selection'
        ASSIGNED = 'assigned', 'Assigned'
        REJECTED = 'rejected', 'Rejected by mentor'
        NOT_SELECTED = 'not_selected', 'Not selected'

    company = models.ForeignKey('companies.Company', on_delete=models.PROTECT, related_name='mentor_approaches')
    mentor = models.ForeignKey('academy.MentorProfile', on_delete=models.PROTECT, related_name='approaches')
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    score = models.FloatField(default=0)
    reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['company', 'mentor'], name='mentor_unique_approach'),
            models.UniqueConstraint(fields=['company'], condition=models.Q(status='assigned'), name='mentor_one_per_sme'),
            models.UniqueConstraint(fields=['mentor'], condition=models.Q(status='assigned'), name='mentor_one_sme_per_mentor'),
        ]


class MentorInvitation(models.Model):
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    email = models.EmailField()
    name = models.CharField(max_length=200)
    profile_data = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=20, default='pending', choices=[('pending', 'Pending'), ('accepted', 'Accepted; profile pending'), ('rejected', 'Rejected'), ('registered', 'Registered'), ('expired', 'Expired')])
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    mentor = models.ForeignKey('academy.MentorProfile', null=True, blank=True, on_delete=models.SET_NULL)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['email'], condition=models.Q(status__in=['pending', 'accepted']), name='mentor_one_open_invitation')]
