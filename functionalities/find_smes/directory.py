import csv
import hashlib
import io
from django.db import transaction
from django.http import JsonResponse
from apps.find_smes.models import BusinessListing


def identity(row):
    key=f"{row['name'].lower()}|{row['latitude']:.5f}|{row['longitude']:.5f}"
    return hashlib.sha256(key.encode()).hexdigest()


def visible(company_id):
    # Registry contents are shared; company_id is ownership, not read visibility.
    return BusinessListing.objects.all()


def rows(company_id):
    result=[]
    for row in visible(company_id).values('name','latitude','longitude','location','precision','match_distance_m','province','service','entry_type','gps_accuracy_m').iterator(chunk_size=2000):
        row['coordinates']=f"{row['latitude']:.5f},{row['longitude']:.5f}"
        row['services']=row['service']
        result.append(row)
    return result


def upload(request):
    from .services import normalise,valid,province_from_filename
    file=request.FILES.get('file')
    if not file:
        return JsonResponse({'error':'CSV file required'},status=400)
    if file.size>20*1024*1024:
        return JsonResponse({'error':'CSV upload limit is 20 MB.'},status=400)
    try:
        incoming=list(csv.DictReader(io.StringIO(file.read().decode('utf-8-sig'))))
        if not incoming or 'name' not in incoming[0] or not ('coordinates' in incoming[0] or {'latitude','longitude'}.issubset(incoming[0])):
            return JsonResponse({'error':'CSV needs name and either coordinates (lat,lon) or latitude and longitude columns.'},status=400)
        if len(incoming)>100000:
            return JsonResponse({'error':'Import at most 100,000 CSV rows at a time.'},status=400)
        default_province=province_from_filename(file.name) or request.POST.get('province') or None
        seen=set(visible(request.user.company_id).values_list('fingerprint',flat=True))
        added=[];rejected=0
        for raw in incoming:
            row=normalise(raw,default_province)
            if not row or not valid(row) or any(len(str(row[key]))>limit for key,limit in [('name',500),('province',100),('service',200),('precision',100),('match_distance_m',100)]):
                rejected+=1;continue
            fingerprint=identity(row)
            if fingerprint in seen:
                continue
            seen.add(fingerprint)
            added.append(BusinessListing(company=None,entry_type='import',source_key='import:'+fingerprint,uploaded_by=request.user,fingerprint=fingerprint,
                **{key:row[key] for key in ['name','latitude','longitude','location','precision','match_distance_m','province','service']}))
        with transaction.atomic():
            before=BusinessListing.objects.filter(entry_type='import').count()
            BusinessListing.objects.bulk_create(added,batch_size=500,ignore_conflicts=True)
            count=BusinessListing.objects.filter(entry_type='import').count()-before
        return JsonResponse({'added':count,'rejected':rejected,'total':visible(request.user.company_id).count()})
    except (UnicodeError,csv.Error):
        return JsonResponse({'error':'Use a valid UTF-8 CSV file.'},status=400)


def import_seed(path):
    from .services import normalise,valid
    objects=[];rejected=0
    with open(path,encoding='utf-8-sig',newline='') as file:
        for index,raw in enumerate(csv.DictReader(file),1):
            row=normalise(raw)
            if not row or not valid(row):
                rejected+=1;continue
            objects.append(BusinessListing(source_key=f'sme-explorer-v1:{index}',fingerprint=identity(row),
                **{key:row[key] for key in ['name','latitude','longitude','location','precision','match_distance_m','province','service']}))
    with transaction.atomic():
        before=BusinessListing.objects.filter(company_id__isnull=True).count()
        BusinessListing.objects.bulk_create(objects,batch_size=500,ignore_conflicts=True)
        total=BusinessListing.objects.filter(company_id__isnull=True).count()
    return {'added':total-before,'total':total,'rejected':rejected}
