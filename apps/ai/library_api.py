from django.utils import timezone
from django.db.models import Count
from rest_framework import serializers, viewsets, permissions
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from apps.accounts.access_policy import ToolPermission
from .models import KnowledgeDomain, AIJob
from .studio_api import CompanyViewSet


class DomainSerializer(serializers.ModelSerializer):
    source_count = serializers.SerializerMethodField()

    class Meta:
        model = KnowledgeDomain
        fields = ['id', 'name', 'color', 'source_count']
        validators = []

    def get_source_count(self, obj):
        return obj.sources.filter(company_id=obj.company_id).count()

    def validate_color(self, value):
        import re
        if not re.fullmatch('#[0-9a-fA-F]{6}', value):
            raise serializers.ValidationError('Use a six-digit hex colour.')
        return value

    def validate_name(self, value):
        query = KnowledgeDomain.objects.filter(company_id=self.context['request'].user.company_id, name=value)
        if self.instance:
            query = query.exclude(pk=self.instance.pk)
        if query.exists():
            raise serializers.ValidationError('This domain already exists.')
        return value


class DomainViewSet(CompanyViewSet):
    queryset = KnowledgeDomain.objects.all()
    serializer_class = DomainSerializer


class JobSerializer(serializers.ModelSerializer):
    execution = serializers.SerializerMethodField()

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if instance.kind == 'page_bot':
            from functionalities.ai.page_bots import accessible_result
            data['result'] = accessible_result(self.context['request'].user, instance.result)
        return data

    def get_execution(self, obj):
        elapsed = max(0, int((timezone.now() - obj.created_at).total_seconds()))
        if obj.status == 'queued':
            return {'progress': 0, 'elapsed_seconds': elapsed, 'message': 'Waiting for the background worker. If this persists, start manage.py run_ai_worker.'}
        if obj.status == 'retrying':
            return {'progress': None, 'elapsed_seconds': elapsed, 'message': 'Previous attempt failed. A retry is scheduled; see the error and next attempt time.'}
        if obj.status == 'completed':
            return {'progress': 100, 'elapsed_seconds': elapsed, 'message': 'Completed.'}
        if obj.kind == 'refine':
            return {'progress': None, 'elapsed_seconds': elapsed, 'message': 'Refining business activities with the configured AI model. The company profile is not saved automatically.'}
        if obj.kind == 'page_bot':
            return {'progress': None, 'elapsed_seconds': elapsed, 'message': 'Retrieving company evidence and preparing your page assistant response. You can continue browsing.'}
        if obj.kind == 'run':
            from .models import AgentRun
            run = AgentRun.objects.filter(company_id=obj.company_id, requested_by_id=obj.requested_by_id, request_key=obj.request_key).first()
            if run:
                return {'progress': run.progress, 'elapsed_seconds': elapsed, 'message': run.events[-1]['message'] if run.events else 'Starting agent checks.'}
        return {'progress': None, 'elapsed_seconds': elapsed, 'message': 'Processing the uploaded file in batches.' if obj.kind == 'ingest' else 'Starting the agent.'}

    class Meta:
        model = AIJob
        fields = ['id', 'kind', 'status', 'attempts', 'available_at', 'result', 'error', 'updated_at', 'execution']


class JobViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [permissions.IsAuthenticated, ToolPermission]
    serializer_class = JobSerializer

    def get_queryset(self):
        return AIJob.objects.filter(company_id=self.request.user.company_id, requested_by=self.request.user).order_by('-id')

    @action(detail=True, methods=['post'])
    def retry(self, request, pk=None):
        job = self.get_object()
        if job.status != 'failed':
            raise ValidationError('Only failed jobs may be retried.')
        AIJob.objects.filter(company_id=request.user.company_id, pk=job.pk, status='failed').update(status='queued', attempts=0, available_at=timezone.now(), error='')
        job.refresh_from_db()
        return Response(self.get_serializer(job).data)
