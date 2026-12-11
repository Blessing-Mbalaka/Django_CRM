"""Company-scoped configuration, durable chats and resumable page-bot jobs."""
import re
from django.db import transaction
from django.db import IntegrityError, OperationalError
from django.shortcuts import get_object_or_404
from rest_framework import permissions, serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from apps.accounts.access_policy import can_access_app
from functionalities.ai import page_bots
from .models import PageBot, BotConversation, BotMessage, Agent, BusinessProfile, BusinessDataRevision
def is_studio_admin(user):
    from apps.accounts.access_policy import can_manage_tool
    return bool(user.is_authenticated and (user.is_superuser or user.role in ('admin', 'dean')) and can_manage_tool(user, 'bot'))



class PageBotAccess(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and can_access_app(request.user, 'bot')


class BotSerializer(serializers.ModelSerializer):
    page = serializers.ChoiceField(choices=page_bots.PAGES)
    capabilities = serializers.ListField(child=serializers.ChoiceField(choices=page_bots.CAPABILITIES), max_length=6)
    retrieval_limit = serializers.IntegerField(min_value=1, max_value=8)
    instructions = serializers.CharField(max_length=2000, allow_blank=True, required=False)

    class Meta:
        model = PageBot
        fields = ['id', 'page', 'name', 'enabled', 'greeting', 'instructions', 'capabilities',
                  'agent', 'model', 'generate_explanation', 'retrieval_limit']
        read_only_fields = ['id']
        validators = []

    def get_fields(self):
        fields = super().get_fields()
        fields['agent'].queryset = Agent.objects.filter(company_id=self.context['request'].user.company_id)
        return fields

    def validate_model(self, value):
        if not re.fullmatch(r'[a-zA-Z0-9._:/-]{1,100}', value):
            raise ValidationError('Choose a valid installed Ollama model name.')
        return value


class AskSerializer(serializers.Serializer):
    path = serializers.CharField(max_length=500)
    question = serializers.CharField(min_length=2, max_length=2000)
    request_key = serializers.UUIDField()
    conversation_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)


class CompanyContextSerializer(serializers.Serializer):
    business_description = serializers.CharField(max_length=6000, allow_blank=True)
    industry = serializers.CharField(max_length=120, allow_blank=True)
    location = serializers.CharField(max_length=200, allow_blank=True)
    interests = serializers.CharField(max_length=6000, allow_blank=True)


@api_view(['GET', 'PATCH'])
@permission_classes([permissions.IsAuthenticated, PageBotAccess])
def company_context(request):
    if request.method == 'PATCH':
        if not is_studio_admin(request.user):
            return Response({'detail': 'Only company administrators can update the saved business profile.'}, status=403)
        serializer = CompanyContextSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            company = type(request.user.company).objects.select_for_update().get(pk=request.user.company_id)
            before = page_bots.company_profile(request.user)
            for field in ['industry', 'location', 'interests']:
                setattr(company, field, serializer.validated_data[field])
            company.save(update_fields=['industry', 'location', 'interests'])
            profile, _ = BusinessProfile.objects.get_or_create(company_id=request.user.company_id)
            profile.business_description = serializer.validated_data['business_description']
            profile.save(update_fields=['business_description', 'updated_at'])
            request.user.company = company
            BusinessDataRevision.objects.create(company_id=company.pk, record_type='bot_company_context',
                record_id=company.pk, before=before, after=page_bots.company_profile(request.user), changed_by=request.user)
    return Response(page_bots.company_profile(request.user))


def message_data(user, message, include_result=True):
    job = message.job
    return {'id': message.pk, 'conversation_id': message.conversation_id, 'question': message.question,
        'page': message.conversation.page, 'status': job.status, 'job_id': job.pk, 'error': job.error,
        'result': page_bots.accessible_result(user, job.result) if include_result and job.status == 'completed' else {},
        'created_at': message.created_at, 'attempts': job.attempts}


@api_view(['GET', 'PUT'])
@permission_classes([permissions.IsAuthenticated, PageBotAccess])
def configurations(request):
    if not is_studio_admin(request.user):
        return Response({'detail': 'Company administrator access is required to configure page bots.'}, status=403)
    if request.method == 'PUT':
        page = request.data.get('page', 'general')
        instance = PageBot.objects.filter(company_id=request.user.company_id, page=page).first()
        serializer = BotSerializer(instance, data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        try:
            serializer.save(company_id=request.user.company_id)
        except IntegrityError:
            raise ValidationError('This page was configured in another session. Reload and try again.')
    return Response({'bots': BotSerializer(PageBot.objects.filter(company_id=request.user.company_id), many=True,
        context={'request': request}).data, 'pages': page_bots.PAGES, 'capabilities': page_bots.CAPABILITIES,
        'agents': list(Agent.objects.filter(company_id=request.user.company_id).values('id', 'name'))})


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, PageBotAccess])
def context(request):
    try:
        page = page_bots.page_context(request.user, request.query_params.get('path', '/'))
        bot = page_bots.configuration(request.user, page)
        enabled = bot.enabled and (not bot.agent_id or bot.agent.enabled)
        return Response({'page': page, 'name': bot.name, 'greeting': bot.greeting, 'enabled': enabled,
            'is_admin': is_studio_admin(request.user), 'model': bot.model,
            'profile_url': '/accounts/profile/', 'settings_url': '/academy/bot-settings/'})
    except ValueError as exc:
        raise ValidationError(str(exc))


@api_view(['GET', 'POST'])
@permission_classes([permissions.IsAuthenticated, PageBotAccess])
def conversations(request):
    if request.method == 'POST':
        serializer = AskSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            message = page_bots.submit(request.user, **serializer.validated_data)
        except ValueError as exc:
            raise ValidationError(str(exc))
        except IntegrityError:
            raise ValidationError('A request is already being submitted. Reload the conversation before retrying.')
        except OperationalError as exc:
            if 'locked' not in str(exc).lower():
                raise
            return Response({'detail':'The database is busy saving another request. Please retry in a moment.'},
                status=503, headers={'Retry-After':'2'})
        return Response(message_data(request.user, message), status=202)
    try:
        page = page_bots.page_context(request.user, request.query_params.get('path', '/'))
    except ValueError as exc:
        raise ValidationError(str(exc))
    rows = BotConversation.objects.filter(company_id=request.user.company_id, requested_by=request.user, page=page)[:30]
    return Response({'conversations': [{'id': row.pk, 'title': row.title, 'page': row.page, 'updated_at': row.updated_at} for row in rows]})


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, PageBotAccess])
def conversation_detail(request, pk):
    conversation = get_object_or_404(BotConversation.objects, company_id=request.user.company_id,
        requested_by=request.user, pk=pk)
    messages = BotMessage.objects.filter(company_id=request.user.company_id, conversation=conversation).select_related('job', 'conversation')
    return Response({'id': conversation.pk, 'page': conversation.page, 'title': conversation.title,
        'messages': [message_data(request.user, message) for message in reversed(list(messages.order_by('-id')[:60]))]})


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, PageBotAccess])
def activity(request):
    """Restore work across all pages after navigation; no browser-owned job state."""
    messages = BotMessage.objects.filter(company_id=request.user.company_id, job__requested_by=request.user,
        job__status__in=['queued', 'running', 'retrying', 'failed', 'completed']).select_related('job', 'conversation').order_by('-id')[:15]
    return Response({'messages': [message_data(request.user, item, include_result=False) for item in messages]})
