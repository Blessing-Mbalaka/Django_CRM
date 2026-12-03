import json
from django.db import transaction
from rest_framework import viewsets, permissions
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from functionalities.ai.compliance import compliance_snapshot
from .models import BusinessProfile, TurnoverDeclaration, ComplianceRule, ComplianceRecord, BusinessDataRevision
from .compliance_serializers import (ProfileSerializer, DeclarationSerializer, ComplianceRuleSerializer, ComplianceRecordSerializer, RevisionSerializer, PROFILE_FIELDS)
from .studio_api import CompanyViewSet, StudioAdministrator, is_studio_admin
from apps.accounts.access_policy import ToolPermission


@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated, ToolPermission, StudioAdministrator])
def refine_business_description(request):
    from rest_framework import serializers
    from functionalities.ai.business_refinement import configuration
    from functionalities.ai.jobs import enqueue
    description = serializers.CharField(min_length=3, max_length=6000).run_validation(request.data.get('description'))
    try:
        configuration(request.user.company_id)
    except ValueError as exc:
        raise ValidationError(str(exc))
    job = enqueue(request.user, 'refine', {'description': description})
    return Response({'job_id': job.pk, 'status': job.status, 'saved': False}, status=202)


@api_view(['GET', 'PATCH'])
@permission_classes([permissions.IsAuthenticated, ToolPermission])
def business_profile(request):
    profile = BusinessProfile.objects.filter(company_id=request.user.company_id).first()
    if request.method == 'PATCH':
        if not is_studio_admin(request.user):
            return Response({'detail': 'Company administrator access is required to change declared business details.'}, status=403)
        with transaction.atomic():
            profile, _ = BusinessProfile.objects.get_or_create(company_id=request.user.company_id)
            profile = BusinessProfile.objects.select_for_update().get(pk=profile.pk, company_id=request.user.company_id)
            serializer = ProfileSerializer(profile, data=request.data, partial=True, context={'request': request})
            serializer.is_valid(raise_exception=True)
            serializer.save()
    else:
        serializer = ProfileSerializer(profile or BusinessProfile(company_id=request.user.company_id))
    return Response(serializer.data)


@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated, ToolPermission, StudioAdministrator])
@transaction.atomic
def import_business_details(request):
    upload = request.FILES.get('file')
    if not upload or upload.size > 1024 * 1024:
        raise ValidationError('Upload a company-details JSON file of at most 1 MB.')
    try:
        payload = json.loads(upload.read().decode('utf-8-sig'))
    except (ValueError, UnicodeError):
        raise ValidationError('Use valid UTF-8 JSON.')
    if not isinstance(payload, dict) or set(payload) - {'profile', 'annual_declarations'}:
        raise ValidationError('The file must contain profile and/or annual_declarations only. Company identity comes from your login.')
    if not isinstance(payload.get('profile', {}), dict) or set(payload.get('profile', {})) - set(PROFILE_FIELDS):
        raise ValidationError('Profile contains unsupported fields. Company ownership cannot be supplied in an upload.')
    rows = payload.get('annual_declarations', [])
    if not isinstance(rows, list) or len(rows) > 20:
        raise ValidationError('At most 20 annual declarations may be imported together.')
    profile, _ = BusinessProfile.objects.get_or_create(company_id=request.user.company_id)
    profile = BusinessProfile.objects.select_for_update().get(pk=profile.pk, company_id=request.user.company_id)
    serializer = ProfileSerializer(profile, data=payload.get('profile', {}), partial=True, context={'request': request})
    serializer.is_valid(raise_exception=True)
    serializer.save()
    declarations = []
    for row in rows:
        if not isinstance(row, dict) or set(row) - set(DeclarationSerializer.Meta.fields) or 'id' in row:
            raise ValidationError('Annual declarations must contain declaration fields only, without company or record IDs.')
        from rest_framework import serializers
        start = serializers.DateField().run_validation(row.get('period_start'))
        end = serializers.DateField().run_validation(row.get('period_end'))
        currency = serializers.CharField(min_length=3, max_length=3).run_validation(row.get('currency', 'ZAR')).upper()
        instance = TurnoverDeclaration.objects.filter(company_id=request.user.company_id, period_start=start, period_end=end, currency=currency).first()
        item = DeclarationSerializer(instance=instance, data=row, context={'request': request})
        item.is_valid(raise_exception=True)
        item.save(company_id=request.user.company_id, declared_by=request.user)
        declarations.append(item.data)
    return Response({'profile': serializer.data, 'annual_declarations': declarations, 'detail': 'Declared company details imported. Values remain owner declarations until supporting evidence is reviewed.'})


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, ToolPermission])
def compliance_assessment(request):
    return Response(compliance_snapshot(request.user, request.user.company_id))


class AdministratorWriteViewSet(CompanyViewSet):
    def get_permissions(self):
        result = super().get_permissions()
        if self.request.method not in permissions.SAFE_METHODS:
            result.append(StudioAdministrator())
        return result


class DeclarationViewSet(AdministratorWriteViewSet):
    queryset = TurnoverDeclaration.objects.all()
    serializer_class = DeclarationSerializer

    def perform_create(self, serializer):
        serializer.save(company_id=self.request.user.company_id, declared_by=self.request.user)

    def perform_update(self, serializer):
        serializer.save(declared_by=self.request.user)


class ComplianceRecordViewSet(AdministratorWriteViewSet):
    queryset = ComplianceRecord.objects.all()
    serializer_class = ComplianceRecordSerializer

    def perform_create(self, serializer):
        serializer.save(company_id=self.request.user.company_id, updated_by=self.request.user)

    def perform_update(self, serializer):
        serializer.save(updated_by=self.request.user)


class RuleViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [permissions.IsAuthenticated, ToolPermission]
    queryset = ComplianceRule.objects.filter(enabled=True)
    serializer_class = ComplianceRuleSerializer
    pagination_class = None


class RevisionViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [permissions.IsAuthenticated, ToolPermission]
    serializer_class = RevisionSerializer

    def get_queryset(self):
        return BusinessDataRevision.objects.filter(company_id=self.request.user.company_id)
