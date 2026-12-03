"""Authenticated, explicitly company-scoped DRF integration for Agent Studio."""
from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import api_view, permission_classes, action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from apps.accounts.access_policy import ToolPermission, can_manage_tool
from functionalities.ai.company_data import financial_snapshot, operational_snapshot
from functionalities.ai.intelligence.maturity import INDICATORS
from functionalities.ai.knowledge import extract_upload, ingest_source
from functionalities.ai.studio import execute, TOOLS
from functionalities.ai.web_sources import fetch_page, validate_url
from .models import AIConfiguration, AllowedWebsite, Agent, AgentWorkflow, KnowledgeSource, AgentRun, MaturityEvidence
from .studio_serializers import (ConfigurationSerializer, WebsiteSerializer, AgentSerializer, WorkflowSerializer,
    SourceSerializer, UploadSerializer, WebsiteImportSerializer, ReviewSerializer, RunRequestSerializer, RunSerializer, MaturityEvidenceSerializer)


class StudioAdministrator(permissions.BasePermission):
    message = 'Your company administrator must configure provider keys, website policy and source verification.'

    def has_permission(self, request, view):
        return bool(request.user.is_authenticated and can_manage_tool(request.user, 'ai') and
            (request.user.is_superuser or request.user.role in ('admin', 'dean')))


@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated, ToolPermission, StudioAdministrator])
def test_gemini(request):
    """Probe the saved provider with synthetic data; never expose its credential."""
    import requests
    import re
    from apps.companies.integrations import decrypt_values
    config = AIConfiguration.objects.filter(company_id=request.user.company_id).first()
    if not config or config.provider != 'gemini' or not config.allow_cloud_data:
        return Response({'detail': 'Save Gemini configuration and enable cloud processing first.'}, status=400)
    if not re.fullmatch(r'[A-Za-z0-9._-]{1,100}', config.model):
        return Response({'detail': 'Save a valid Gemini model ID first.'}, status=400)
    record = type('CredentialRecord', (), {'company_id': config.company_id, 'provider': 'gemini_ai', 'encrypted_settings': config.encrypted_key})()
    session = requests.Session()
    session.trust_env = False
    try:
        key = decrypt_values(record).get('api_key', '')
        if not key:
            return Response({'detail': 'Save a Gemini API key first.'}, status=400)
        response = session.post(f'https://generativelanguage.googleapis.com/v1beta/models/{config.model}:generateContent',
            headers={'x-goog-api-key': key}, json={'contents': [{'parts': [{'text': 'Reply with OK only.'}]}]},
            timeout=(5, 30), allow_redirects=False)
        if response.status_code != 200:
            try:
                provider_error = response.json().get('error', {})
                provider_status = str(provider_error.get('status', ''))[:80]
                provider_message = str(provider_error.get('message', ''))
                provider_message = provider_message.replace(key, '[redacted]')
                provider_message = re.sub(r'AIza[A-Za-z0-9_-]+', '[redacted]', provider_message)[:600]
            except (ValueError, AttributeError, TypeError):
                provider_status, provider_message = '', ''
            guidance = {503: 'Google returned service unavailable even for the minimal OK-only request. No advisor tools, company data or JSON schema were used.',
                429: 'The API project rate limit or quota was reached.', 404: 'The selected model was not found for this API key.',
                403: 'The API project or key does not have access.', 401: 'Google rejected the saved API key.'}
            explanation = (provider_status + ': ' + provider_message).strip(': ')
            return Response({'detail': f'Minimal Gemini test failed (HTTP {response.status_code}, model {config.model}). ' + (explanation or guidance.get(response.status_code, 'Google rejected the basic text request.')),
                'provider_http_status': response.status_code, 'model': config.model, 'test': 'minimal_text'}, status=400)
        body = response.json()
        answer = ''.join(part.get('text', '') for candidate in body.get('candidates', []) for part in candidate.get('content', {}).get('parts', []) if not part.get('thought')).strip()
        if not answer:
            return Response({'detail': 'Google returned HTTP 200 but no answer text for the minimal test.', 'provider_http_status': 200}, status=400)
        return Response({'message': 'Minimal Gemini text generation succeeded. This confirms provider access; advisor validation is a separate check.',
            'model': config.model, 'answer': answer[:500], 'test': 'minimal_text', 'provider_http_status': 200})
    except ValueError as exc:
        return Response({'detail': str(exc)}, status=400)
    except requests.RequestException:
        return Response({'detail': 'Cannot reach Gemini from this server. Check internet connectivity.'}, status=400)
    except Exception:
        return Response({'detail': 'Cannot test Gemini. Check encryption configuration and restart the server.'}, status=400)
    finally:
        session.close()


def is_studio_admin(user):
    return can_manage_tool(user, 'ai') and (user.is_superuser or user.role in ('admin', 'dean'))


@api_view(['GET', 'PATCH'])
@permission_classes([permissions.IsAuthenticated, ToolPermission])
def configuration(request):
    record = AIConfiguration.objects.filter(company_id=request.user.company_id).first()
    if request.method == 'PATCH':
        if not is_studio_admin(request.user):
            return Response({'detail': StudioAdministrator.message}, status=403)
        record = record or AIConfiguration.objects.create(company_id=request.user.company_id)
        serializer = ConfigurationSerializer(record, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
    else:
        serializer = ConfigurationSerializer(record or AIConfiguration(company_id=request.user.company_id))
    return Response(serializer.data)


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, ToolPermission])
def studio_context(request):
    from functionalities.ai.compliance import compliance_snapshot
    sources = KnowledgeSource.objects.filter(company_id=request.user.company_id)
    return Response({'company': {'id': request.user.company_id, 'name': request.user.company.name, 'code': request.user.company.slug},
        'can_manage': can_manage_tool(request.user, 'ai'), 'is_admin': is_studio_admin(request.user), 'tools': TOOLS, 'maturity_indicators': INDICATORS,
        'compliance': compliance_snapshot(request.user, request.user.company_id), 'knowledge': {'total': sources.count(), 'verified': sources.filter(status='verified', rights_confirmed=True).count()},
        'data': financial_snapshot(request.user, request.user.company_id), 'operations': operational_snapshot(request.user, request.user.company_id),
        'workflow': ['Configure company AI and website policy', 'Upload sources and review cleaned text', 'Verify and attach sources to an agent', 'Enable read-only tools and run', 'Review evidence and recommendations']})


class CompanyViewSet(viewsets.ModelViewSet):
    permission_classes = [permissions.IsAuthenticated, ToolPermission]
    http_method_names = ['get', 'post', 'patch', 'put', 'head', 'options']
    pagination_class = None

    def get_queryset(self):
        return self.queryset.filter(company_id=self.request.user.company_id)

    def perform_create(self, serializer):
        serializer.save(company_id=self.request.user.company_id)


class WebsiteViewSet(CompanyViewSet):
    queryset = AllowedWebsite.objects.all()
    serializer_class = WebsiteSerializer

    def get_permissions(self):
        result = super().get_permissions()
        if self.request.method not in permissions.SAFE_METHODS:
            result.append(StudioAdministrator())
        return result


class AgentViewSet(CompanyViewSet):
    queryset = Agent.objects.all()
    serializer_class = AgentSerializer


class WorkflowViewSet(CompanyViewSet):
    queryset = AgentWorkflow.objects.all()
    serializer_class = WorkflowSerializer


class SourceViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [permissions.IsAuthenticated, ToolPermission]
    serializer_class = SourceSerializer
    pagination_class = None

    @action(detail=True, methods=['get'])
    def download(self, request, pk=None):
        from django.http import FileResponse, Http404
        source = self.get_object()
        if not source.original_file:
            raise Http404('The original file was not retained for this source. Please upload it again to enable downloading.')
        try:
            handle = source.original_file.open('rb')
        except (OSError, ValueError):
            raise Http404('The original file is unavailable. Please contact your company administrator.')
        response = FileResponse(handle, as_attachment=True, filename=source.original_filename or 'document', content_type='application/octet-stream')
        response['X-Content-Type-Options'] = 'nosniff'
        response['Cache-Control'] = 'private, no-store'
        return response

    def get_queryset(self):
        from functionalities.ai.data_access import source_queryset
        query = source_queryset(self.request.user)
        for field in ['domain_id', 'status', 'kind']:
            if self.request.query_params.get(field):
                query = query.filter(**{field: self.request.query_params[field]})
        if self.request.query_params.get('search'):
            query = query.filter(title__icontains=self.request.query_params['search'])
        return query

    def list(self, request, *args, **kwargs):
        # Large text is returned only for an explicitly opened review preview.
        rows = self.get_queryset().defer('cleaned_text')
        serializer = self.get_serializer(rows, many=True)
        serializer.child.fields.pop('cleaned_text')
        return Response(serializer.data)

    @action(detail=False, methods=['post'])
    def upload(self, request):
        serializer = UploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = dict(serializer.validated_data)
        upload = values.pop('file')
        background = values.pop('background', False)
        domain_id = values.get('domain_id')
        from .models import KnowledgeDomain
        if domain_id and not KnowledgeDomain.objects.filter(company_id=request.user.company_id, pk=domain_id).exists():
            raise ValidationError('Choose a domain belonging to your company.')
        from functionalities.ai.knowledge import MAX_UPLOAD
        if upload.size > MAX_UPLOAD:
            raise ValidationError('Upload limit is 300 MB.')
        if background or upload.size > 10 * 1024 * 1024:
            from functionalities.ai.jobs import enqueue
            job = enqueue(request.user, 'ingest', {'name': upload.name, 'metadata': values})
            try:
                job.upload.save(upload.name, upload, save=True)
                job.status = 'queued'
                job.save(update_fields=['status'])
            except Exception:
                job.delete()
                raise ValidationError('The uploaded file could not be saved. Check available disk space.')
            return Response({'job_id': job.pk, 'status': job.status}, status=202)
        try:
            source = ingest_source(request.user, values, extract_upload(upload))
            if not source.original_file:
                upload.seek(0)
                source.original_file.save(upload.name, upload, save=False)
                source.original_filename = upload.name[:255]
                source.save(update_fields=['original_file', 'original_filename'])
        except Exception as exc:
            message = str(exc) if isinstance(exc, (ValueError, UnicodeError)) else 'The document could not be parsed. Use a valid PDF, DOCX or cleaned UTF-8 text file.'
            raise ValidationError({'file': message})
        return Response(SourceSerializer(source).data, status=201)

    @action(detail=False, methods=['post'], url_path='import-website')
    def import_website(self, request):
        serializer = WebsiteImportSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        try:
            url, text = fetch_page(values['url'], request.user.company_id)
            source = ingest_source(request.user, {'title': values['title'], 'kind': 'website', 'source_url': url,
                'license': values['license'], 'rights_confirmed': True}, [('website text', text)])
        except (ValueError, OSError) as exc:
            raise ValidationError({'url': str(exc) if isinstance(exc, ValueError) else 'Website could not be reached. Check network access and the allowlist.'})
        return Response(SourceSerializer(source).data, status=201)

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated, ToolPermission, StudioAdministrator])
    def review(self, request, pk=None):
        source = self.get_object()
        if source.status in ('indexing', 'failed'):
            raise ValidationError('Wait for successful ingestion before reviewing this source. Retry failed ingestion from Background tasks.')
        serializer = ReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if serializer.validated_data['status'] == 'verified' and not source.rights_confirmed:
            raise ValidationError('Rights confirmation is required before verification.')
        for key, value in serializer.validated_data.items():
            setattr(source, key, value)
        source.reviewed_by = request.user
        source.reviewed_at = timezone.now()
        source.save(update_fields=['status', 'review_notes', 'reviewed_by', 'reviewed_at', 'access_tool'])
        return Response(SourceSerializer(source).data)

    @action(detail=True, methods=['post'])
    def classify(self, request, pk=None):
        source = self.get_object()
        from .models import KnowledgeDomain
        domain_id = request.data.get('domain_id')
        source.domain = get_object_or_404(KnowledgeDomain.objects.filter(company_id=request.user.company_id), pk=domain_id) if domain_id else None
        source.save(update_fields=['domain'])
        return Response(SourceSerializer(source).data)

    @action(detail=True, methods=['get'])
    def chunks(self, request, pk=None):
        source = self.get_object()
        from rest_framework.pagination import PageNumberPagination
        paginator = PageNumberPagination()
        paginator.page_size = 20
        records = source.chunks.filter(company_id=request.user.company_id).order_by('position')
        page = paginator.paginate_queryset(records, request)
        return paginator.get_paginated_response([{'position': item.position, 'locator': item.locator, 'text': item.text} for item in page])


class EvidenceViewSet(CompanyViewSet):
    queryset = MaturityEvidence.objects.all()
    serializer_class = MaturityEvidenceSerializer

    def get_permissions(self):
        result = super().get_permissions()
        if self.request.method not in permissions.SAFE_METHODS:
            result.append(StudioAdministrator())
        return result

    def perform_create(self, serializer):
        values = serializer.validated_data
        if MaturityEvidence.objects.filter(company_id=self.request.user.company_id, indicator=values['indicator']).exists():
            raise ValidationError({'indicator': 'Evidence already exists for this indicator; edit that record.'})
        serializer.save(company_id=self.request.user.company_id, recorded_by=self.request.user)

    def perform_update(self, serializer):
        if MaturityEvidence.objects.filter(company_id=self.request.user.company_id, indicator=serializer.validated_data.get('indicator', serializer.instance.indicator)).exclude(pk=serializer.instance.pk).exists():
            raise ValidationError({'indicator': 'Evidence already exists for this indicator.'})
        serializer.save(recorded_by=self.request.user)


class RunViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [permissions.IsAuthenticated, ToolPermission]
    serializer_class = RunSerializer

    def get_queryset(self):
        return AgentRun.objects.filter(company_id=self.request.user.company_id, requested_by=self.request.user)

    def create(self, request):
        serializer = RunRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = dict(serializer.validated_data)
        config = AIConfiguration.objects.filter(company_id=request.user.company_id).first()
        if config and config.provider == 'ollama' and (config.model or 'tinyllama:latest').lower().startswith('tinyllama'):
            values['ai_explanation'] = True
        background = values.pop('background', False)
        agent = workflow = None
        if 'agent_id' in values:
            agent = get_object_or_404(Agent.objects.filter(company_id=request.user.company_id), pk=values.pop('agent_id'))
        if 'workflow_id' in values:
            workflow = get_object_or_404(AgentWorkflow.objects.filter(company_id=request.user.company_id), pk=values.pop('workflow_id'))
        if values.get('parent_run_id'):
            parent = get_object_or_404(AgentRun.objects.filter(company_id=request.user.company_id,requested_by=request.user,status='completed'),pk=values['parent_run_id'])
            if (parent.agent_id,parent.workflow_id) != (getattr(agent,'pk',None),getattr(workflow,'pk',None)):
                raise ValidationError('Continue with the same agent, or start a new conversation.')
            from apps.accounts.access_policy import can_access_app
            if any(not can_access_app(request.user,module) for module in parent.result.get('access_modules',[])):
                raise ValidationError('Access to this conversation\'s underlying data has changed. Start a new conversation.')
        if agent and 'compliance' in agent.tools and set(agent.tools) <= {'compliance', 'knowledge'} and not values.get('ai_explanation'):
            background = False  # Pure local rule checks need neither a worker nor a model.
        if agent and 'compliance' in agent.tools and set(agent.tools) <= {'compliance', 'knowledge'}:
            from functionalities.ai.compliance import compliance_snapshot
            if compliance_snapshot(request.user, request.user.company_id).get('missing_details'):
                background = False
        if background:
            from functionalities.ai.jobs import enqueue
            payload = {**values, 'request_key': str(values['request_key'])}
            if agent:
                payload['agent_id'] = agent.pk
            if workflow:
                payload['workflow_id'] = workflow.pk
            try:
                job = enqueue(request.user, 'run', payload)
            except ValueError as exc:
                raise ValidationError(str(exc))
            return Response({'job_id': job.pk, 'status': job.status}, status=202)
        try:
            run = execute(request.user, agent=agent, workflow=workflow, **values)
        except ValueError as exc:
            raise ValidationError(str(exc))
        return Response(self.get_serializer(run).data, status=422 if run.status == 'failed' else 200)
