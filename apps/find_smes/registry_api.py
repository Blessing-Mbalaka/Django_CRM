import math
from django.db import transaction
from rest_framework import serializers
from rest_framework.decorators import api_view,permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from apps.accounts.access_policy import ToolPermission,can_access_app
from .models import BusinessListing
from functionalities.find_smes.directory import identity


class RegistrationSerializer(serializers.Serializer):
    name=serializers.CharField(max_length=500)
    latitude=serializers.FloatField()
    longitude=serializers.FloatField()
    location=serializers.CharField(max_length=3000,allow_blank=True,required=False,default='')
    province=serializers.CharField(max_length=100)
    service=serializers.CharField(max_length=200)
    gps_accuracy_m=serializers.FloatField(allow_null=True,required=False,default=None)

    def validate(self,data):
        from functionalities.find_smes.services import in_sa,PROVINCES
        if not in_sa(data['latitude'],data['longitude']):
            raise serializers.ValidationError('Capture a valid GPS position in South Africa.')
        if data['province'] not in PROVINCES.values():
            raise serializers.ValidationError({'province':'Select a South African province.'})
        accuracy=data.get('gps_accuracy_m')
        if accuracy is not None and (not math.isfinite(accuracy) or accuracy<0):
            raise serializers.ValidationError({'gps_accuracy_m':'GPS accuracy must be a nonnegative finite number.'})
        return data


@api_view(['GET','POST'])
@permission_classes([IsAuthenticated,ToolPermission])
def my_business(request):
    from functionalities.find_smes.services import PROVINCES,SERVICES
    if request.method=='POST':
        if any(key in request.data for key in ['id','company','company_id','source_key','uploaded_by','entry_type']):
            return Response({'error':'Business ownership comes from your signed-in company. Do not submit another company or registry ID.'},status=400)
        serializer=RegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values=dict(serializer.validated_data)
        for key in ['latitude','longitude']:values[key]=round(values[key],5)
        values.update(precision='GPS (business-submitted)',fingerprint=identity(values),uploaded_by=request.user)
        with transaction.atomic():
            # The signed-in company is the only editable entry; never accept a target ID.
            row,created=BusinessListing.objects.update_or_create(company_id=request.user.company_id,entry_type='registration',
                defaults={**values,'source_key':f'company-registration:{request.user.company_id}'})
        return Response({'saved':True,'created':created,'id':row.pk,'message':'Your business is published in the shared SME registry.'},status=201 if created else 200)
    row=BusinessListing.objects.filter(company_id=request.user.company_id,entry_type='registration').first()
    fields=['name','latitude','longitude','location','province','service','gps_accuracy_m']
    return Response({'exists':row is not None,'business':{field:getattr(row,field) for field in fields} if row else {'name':request.user.company.name},
        'provinces':sorted(set(PROVINCES.values())),'services':SERVICES,'can_register':can_access_app(request.user,'find_smes','POST')})
