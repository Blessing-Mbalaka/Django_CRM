from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import reverse
from rest_framework.decorators import api_view,permission_classes
from rest_framework.permissions import IsAuthenticated
from apps.accounts.access_policy import ToolPermission,can_access_app
from functionalities.find_smes import services
from functionalities.find_smes.directory import upload


def can_import(user):
    return bool(user.is_superuser or (user.company.is_original and user.role in ('admin','dean')))


def workspace(request,active):
    items=[{'label':'Find SMEs','url':reverse('find_smes:index'),'is_active':active=='map','svg_path':'M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 1 1 16 0ZM15 10a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z'},
        {'label':'My business registry entry','url':reverse('find_smes:my-business'),'is_active':active=='registration','svg_path':'M4 21V3h11v18M15 9h5v12M8 7h3M8 11h3M8 15h3'}]
    if can_import(request.user):
        items.append({'label':'Import registry CSV','url':reverse('find_smes:index')+'#csv-import','svg_path':'M12 3v12M7 8l5-5 5 5M4 14v7h16v-7'})
    return {'tool_sidebar_title':'Find SMEs','tool_navigation':[{'key':'find-smes','label':'SME registry','items':items}],
        'can_import':can_import(request.user) and can_access_app(request.user,'find_smes','POST'),
        'can_register':can_access_app(request.user,'find_smes','POST')}


@login_required
def index(request):
    # The normal middleware applies the same tool access policy as the other tools.
    if not can_access_app(request.user,'find_smes'):
        return JsonResponse({'error':'Your company administrator has not granted Find SMEs access.'},status=403)
    return render(request,'find_smes/index.html',workspace(request,'map'))


@login_required
def registry_page(request):
    if not can_access_app(request.user,'find_smes'):
        return JsonResponse({'error':'Your company administrator has not granted Find SMEs access.'},status=403)
    return render(request,'find_smes/my_business.html',workspace(request,'registration'))


@api_view(['GET','POST'])
@permission_classes([IsAuthenticated,ToolPermission])
def endpoint(request,path):
    routes={'businesses':services.businesses,'filters':services.filters,'template.csv':services.template,
        'nearby':services.nearby_local,'geocode':services.geocode,'route':services.route,
        'afrigis/status':services.status,'afrigis/nearby':services.nearby,'afrigis/details':services.afrigis_details,'afrigis/search':services.afrigis_search}
    if path=='upload':
        if not can_import(request.user):
            return JsonResponse({'error':'Bulk CSV imports are restricted to platform administrators. Use My business registry entry to register your own business.'},status=403)
        result=upload(request) if request.method=='POST' else JsonResponse({'error':'Use POST to upload a CSV.'},status=405)
    elif path not in routes:
        result=JsonResponse({'error':'Endpoint not found.'},status=404)
    elif request.method!='GET':
        result=JsonResponse({'error':'Use GET for this operation.'},status=405)
    else:
        result=routes[path](request)
    if isinstance(result,tuple):
        response,status=result;response.status_code=status;return response
    return result
