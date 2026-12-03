from django.db import transaction
from rest_framework import serializers, permissions
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied
from apps.accounts.access_policy import ToolPermission
from .models import MaturityProfile, KnowledgeSource
from .studio_api import StudioAdministrator, is_studio_admin
from .studio_serializers import AgentSerializer
from functionalities.ai.maturity_advisor import maturity_snapshot, ensure_advisor, PROFILE_FIELDS
from functionalities.ai.intelligence.maturity import FACTORS
from functionalities.ai.compliance import record_revision, public_values


class ProfileSerializer(serializers.ModelSerializer):
    source_id = serializers.IntegerField(required=False,allow_null=True,min_value=1)

    class Meta:
        model = MaturityProfile
        fields = [*PROFILE_FIELDS,'source_id','updated_at']
        read_only_fields = ['updated_at']
        extra_kwargs = {field:{'max_length':3000} for field in [*FACTORS,'rationale']}

    def validate_source_id(self,value):
        if value is not None and not KnowledgeSource.objects.filter(pk=value,company_id=self.context['request'].user.company_id,status='verified',rights_confirmed=True,kind='procedure').exists():
            raise serializers.ValidationError('Choose a verified company procedure belonging to your company, or leave blank.')
        return value


@api_view(['GET','PATCH'])
@permission_classes([permissions.IsAuthenticated,ToolPermission])
def profile(request):
    record = MaturityProfile.objects.filter(company_id=request.user.company_id).first()
    if request.method=='PATCH':
        if not is_studio_admin(request.user):
            raise PermissionDenied('Company administrator access is required to update maturity facts.')
        with transaction.atomic():
            record, _ = MaturityProfile.objects.get_or_create(company_id=request.user.company_id,defaults={'recorded_by':request.user})
            record = MaturityProfile.objects.select_for_update().get(pk=record.pk)
            before = public_values(record,[*PROFILE_FIELDS,'source_id'])
            serializer = ProfileSerializer(record,data=request.data,partial=True,context={'request':request})
            serializer.is_valid(raise_exception=True)
            serializer.save(recorded_by=request.user)
            record_revision(request.user,record,before,public_values(record,[*PROFILE_FIELDS,'source_id']))
    else:
        serializer = ProfileSerializer(record or MaturityProfile(company_id=request.user.company_id))
    return Response(serializer.data)


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated,ToolPermission])
def assessment(request):
    return Response({'assessment':maturity_snapshot(request.user,request.user.company_id),'factors':FACTORS})


@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated,ToolPermission,StudioAdministrator])
def setup(request):
    return Response(AgentSerializer(ensure_advisor(request.user),context={'request':request}).data)
