"""Explicit participant access, including an assigned mentor in another business."""
from django.db.models import Q
from .models import MentorshipBooking, Conversation, ChatMessage


def bookings_for(user):
    return MentorshipBooking.all_companies.filter(
        Q(learner=user, company_id=user.company_id) | Q(mentor__user=user)
    ).filter(company__is_active=True, learner__is_active=True, mentor__user__is_active=True)


def conversations_for(user):
    return Conversation.all_companies.filter(booking__in=bookings_for(user))


def messages_for(user):
    return ChatMessage.all_companies.filter(conversation__in=conversations_for(user))
