import re
from django.db import transaction
from rest_framework import serializers
from apps.companies.integrations import encrypt_values
from functionalities.ai.intelligence.maturity import INDICATORS
from functionalities.ai.studio import TOOLS
from functionalities.ai.web_sources import normalize_hostname
from .models import (AIConfiguration, AllowedWebsite, Agent, AgentSource, AgentWorkflow, WorkflowStep,
    KnowledgeSource, AgentRun, MaturityEvidence)


class ConfigurationSerializer(serializers.ModelSerializer):
    api_key = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=500)
    clear_api_key = serializers.BooleanField(write_only=True, required=False, default=False)
    has_api_key = serializers.SerializerMethodField()

    class Meta:
        model = AIConfiguration
        fields = ['id', 'provider', 'model', 'embedding_model', 'allow_local_fallback', 'allow_cloud_data', 'web_enabled', 'api_key', 'clear_api_key', 'has_api_key', 'updated_at']
        read_only_fields = ['id', 'updated_at']

    def get_has_api_key(self, obj):
        return bool(obj.encrypted_key)

    def validate_model(self, value):
        if value and not re.fullmatch(r'[A-Za-z0-9._:-]{1,100}', value):
            raise serializers.ValidationError('Use a bare Gemini model ID without URL or path.')
        return value

    def update(self, instance, validated_data):
        api_key = validated_data.pop('api_key', '')
        if validated_data.pop('clear_api_key', False):
            instance.encrypted_key = ''
        if api_key:
            try:
                instance.encrypted_key = encrypt_values(instance.company_id, 'gemini_ai', {'api_key': api_key})
            except Exception:
                raise serializers.ValidationError({'api_key': 'Configure COMPANY_INTEGRATION_ENCRYPTION_KEY before saving a provider key.'})
        return super().update(instance, validated_data)


class WebsiteSerializer(serializers.ModelSerializer):
    class Meta:
        model = AllowedWebsite
        fields = ['id', 'hostname', 'enabled']
        validators = []

    def validate_hostname(self, value):
        try:
            value = normalize_hostname(value)
        except (ValueError, UnicodeError) as exc:
            raise serializers.ValidationError(str(exc))
        query = AllowedWebsite.objects.filter(company_id=self.context['request'].user.company_id, hostname=value)
        if self.instance:
            query = query.exclude(pk=self.instance.pk)
        if query.exists():
            raise serializers.ValidationError('This hostname is already configured for your company.')
        return value


class SourceSerializer(serializers.ModelSerializer):
    download_url = serializers.SerializerMethodField()

    def get_download_url(self, obj):
        return f'/api/v1/ai/studio/sources/{obj.pk}/download/' if obj.original_file else ''

    chunk_count = serializers.SerializerMethodField()

    class Meta:
        model = KnowledgeSource
        fields = ['id', 'title', 'kind', 'domain_id', 'access_tool', 'author', 'source_url', 'license', 'rights_confirmed', 'status', 'cleaned_text',
            'checksum', 'cleaning_report', 'review_notes', 'reviewed_at', 'created_at', 'chunk_count', 'download_url', 'original_filename']
        read_only_fields = fields

    def get_chunk_count(self, obj):
        return obj.chunks.filter(company_id=obj.company_id).count()


class UploadSerializer(serializers.Serializer):
    background = serializers.BooleanField(required=False, default=False)
    domain_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    title = serializers.CharField(max_length=250)
    kind = serializers.ChoiceField(choices=['textbook', 'procedure', 'teaching_note'])
    author = serializers.CharField(max_length=180, required=False, allow_blank=True, default='')
    source_url = serializers.URLField(max_length=1000, required=False, allow_blank=True, default='')
    license = serializers.CharField(max_length=180)
    rights_confirmed = serializers.BooleanField()
    file = serializers.FileField()

    def validate(self, values):
        if not values['rights_confirmed']:
            raise serializers.ValidationError('Confirm that you may use and process this source.')
        if values['kind'] == 'textbook' and (not values['author'] or not values['source_url']):
            raise serializers.ValidationError('Textbooks need author and publisher/source URL for provenance.')
        return values


class WebsiteImportSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=250)
    url = serializers.URLField(max_length=1000)
    license = serializers.CharField(max_length=180)
    rights_confirmed = serializers.BooleanField()

    def validate_rights_confirmed(self, value):
        if not value:
            raise serializers.ValidationError('Confirm permission to store and process this page.')
        return value


class ReviewSerializer(serializers.Serializer):
    access_tool = serializers.ChoiceField(choices=KnowledgeSource._meta.get_field('access_tool').choices, required=False)
    status = serializers.ChoiceField(choices=['verified', 'rejected', 'pending'])
    review_notes = serializers.CharField(min_length=10, max_length=4000)


class AgentSerializer(serializers.ModelSerializer):
    tools = serializers.ListField(child=serializers.ChoiceField(choices=TOOLS), allow_empty=False, max_length=7)
    source_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), required=False, max_length=100, write_only=True)
    objective = serializers.CharField(max_length=6000)

    class Meta:
        model = Agent
        fields = ['id', 'name', 'objective', 'function', 'tools', 'source_ids', 'enabled', 'updated_at']
        read_only_fields = ['id', 'updated_at']
        validators = []

    def validate_name(self, value):
        query = Agent.objects.filter(company_id=self.context['request'].user.company_id, name=value)
        if self.instance:
            query = query.exclude(pk=self.instance.pk)
        if query.exists():
            raise serializers.ValidationError('An agent with this name already exists in your company.')
        return value

    def validate_source_ids(self, values):
        ids = set(values)
        company_id = self.context['request'].user.company_id
        if KnowledgeSource.objects.filter(company_id=company_id, id__in=ids).count() != len(ids):
            raise serializers.ValidationError('All sources must belong to your company.')
        return list(dict.fromkeys(values))

    def to_representation(self, instance):
        result = super().to_representation(instance)
        result['source_ids'] = list(AgentSource.objects.filter(company_id=instance.company_id, agent=instance).values_list('source_id', flat=True))
        return result

    @transaction.atomic
    def create(self, validated_data):
        source_ids = validated_data.pop('source_ids', [])
        agent = super().create(validated_data)
        self.save_sources(agent, source_ids)
        return agent

    @transaction.atomic
    def update(self, instance, validated_data):
        source_ids = validated_data.pop('source_ids', None)
        instance = super().update(instance, validated_data)
        if source_ids is not None:
            self.save_sources(instance, source_ids)
        return instance

    def save_sources(self, agent, ids):
        AgentSource.objects.filter(company_id=agent.company_id, agent=agent).delete()
        for source_id in ids:
            AgentSource.objects.create(company_id=agent.company_id, agent=agent, source_id=source_id)


class WorkflowSerializer(serializers.ModelSerializer):
    agent_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), min_length=1, max_length=3, write_only=True)

    class Meta:
        model = AgentWorkflow
        fields = ['id', 'name', 'enabled', 'agent_ids']
        validators = []

    def validate_name(self, value):
        query = AgentWorkflow.objects.filter(company_id=self.context['request'].user.company_id, name=value)
        if self.instance:
            query = query.exclude(pk=self.instance.pk)
        if query.exists():
            raise serializers.ValidationError('This company already has a workflow with this name.')
        return value

    def validate_agent_ids(self, values):
        if len(set(values)) != len(values):
            raise serializers.ValidationError('Choose distinct agents in execution order.')
        if Agent.objects.filter(company_id=self.context['request'].user.company_id, id__in=values, enabled=True).count() != len(values):
            raise serializers.ValidationError('Choose enabled agents belonging to your company.')
        return values

    def to_representation(self, instance):
        result = super().to_representation(instance)
        result['agent_ids'] = list(instance.steps.filter(company_id=instance.company_id).order_by('position').values_list('agent_id', flat=True))
        return result

    @transaction.atomic
    def create(self, validated_data):
        ids = validated_data.pop('agent_ids')
        workflow = super().create(validated_data)
        self.save_steps(workflow, ids)
        return workflow

    @transaction.atomic
    def update(self, instance, validated_data):
        ids = validated_data.pop('agent_ids', None)
        instance = super().update(instance, validated_data)
        if ids is not None:
            self.save_steps(instance, ids)
        return instance

    def save_steps(self, workflow, ids):
        workflow.steps.filter(company_id=workflow.company_id).delete()
        for position, agent_id in enumerate(ids):
            WorkflowStep.objects.create(company_id=workflow.company_id, workflow=workflow, agent_id=agent_id, position=position)


class MaturityEvidenceSerializer(serializers.ModelSerializer):
    indicator = serializers.ChoiceField(choices=INDICATORS)
    score = serializers.IntegerField(min_value=0, max_value=4)
    source_id = serializers.IntegerField(min_value=1)
    rationale = serializers.CharField(min_length=10, max_length=4000)

    class Meta:
        model = MaturityEvidence
        fields = ['id', 'indicator', 'score', 'source_id', 'rationale', 'updated_at']
        read_only_fields = ['id', 'updated_at']
        validators = []

    def validate_source_id(self, value):
        if not KnowledgeSource.objects.filter(company_id=self.context['request'].user.company_id, id=value, status='verified', rights_confirmed=True, kind='procedure').exists():
            raise serializers.ValidationError('Choose a verified company procedure as evidence.')
        return value

class RunRequestSerializer(serializers.Serializer):
    parent_run_id = serializers.IntegerField(required=False, min_value=1)
    ai_explanation = serializers.BooleanField(required=False, default=False)
    optimise_query = serializers.BooleanField(required=False, default=False)
    background = serializers.BooleanField(required=False, default=False)
    agent_id = serializers.IntegerField(min_value=1, required=False)
    workflow_id = serializers.IntegerField(min_value=1, required=False)
    question = serializers.CharField(min_length=3, max_length=4000)
    request_key = serializers.UUIDField()
    web_urls = serializers.ListField(child=serializers.URLField(max_length=1000), max_length=2, required=False, default=list)

    def validate(self, values):
        if ('agent_id' in values) == ('workflow_id' in values):
            raise serializers.ValidationError('Select exactly one agent or workflow.')
        return values


class RunSerializer(serializers.ModelSerializer):
    parent_run_id = serializers.SerializerMethodField()

    def get_parent_run_id(self, obj):
        return obj.request_options.get('parent_run_id')

    def to_representation(self, instance):
        result = super().to_representation(instance)
        request = self.context.get('request')
        if request:
            from apps.accounts.access_policy import can_access_app
            required = instance.result.get('access_modules', [])
            from functionalities.ai.data_access import run_data_allowed
            if not run_data_allowed(request.user, instance.result):
                result.update(question='Access to underlying company data was revoked.', result={}, events=[], error='')
        return result

    class Meta:
        model = AgentRun
        fields = ['id', 'agent_id', 'workflow_id', 'parent_run_id', 'question', 'status', 'progress', 'events', 'result', 'error', 'created_at', 'finished_at', 'request_key']
        read_only_fields = fields
