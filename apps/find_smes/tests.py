import csv
import io
from unittest.mock import Mock,patch
from django.test import TestCase,Client
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.cache import cache
from apps.accounts.models import User,UserToolAccess
from apps.accounts.test_helpers import verified_user
from apps.companies.models import Company,CompanyIntegration
from apps.companies.tenancy import company_context
from apps.companies.integrations import encrypt_values
from .models import BusinessListing
from functionalities.find_smes.directory import identity
from functionalities.find_smes import services
from functionalities.find_smes.providers import token

BASE='/find-smes/api/'


class FindSMEsTests(TestCase):
    def setUp(self):
        self.alpha=Company.objects.create(name='Finder Alpha',slug='finder-alpha')
        self.beta=Company.objects.create(name='Finder Beta',slug='finder-beta')
        self.owner=verified_user(User.objects,company=self.alpha,username='owner',role='admin')
        self.owner.is_superuser=True;self.owner.save(update_fields=['is_superuser'])
        self.other=verified_user(User.objects,company=self.beta,username='owner',role='admin')
        self.viewer=verified_user(User.objects,company=self.alpha,username='viewer',role='staff')
        for name,lat,province,service in [('Shared Coffee',-25.75,'Gauteng','Restaurants & Takeaways'),('Shared Clinic',-25.76,'Gauteng','Health & Pharmacy'),('Cape Shop',-33.9,'Western Cape','Clothing & Retail')]:
            row={'name':name,'latitude':lat,'longitude':28.2 if province=='Gauteng' else 18.4}
            BusinessListing.objects.create(**row,province=province,service=service,fingerprint=identity(row))
        self.client.force_login(self.owner)
        services._geocode_cache.clear()

    def upload(self,text,filename='sa_gp_test.csv'):
        return self.client.post(BASE+'upload',{'file':SimpleUploadedFile(filename,text.encode('utf-8'),content_type='text/csv')})

    def test_directory_and_launcher_use_existing_application_shell(self):
        page=self.client.get('/find-smes/')
        self.assertEqual(page.status_code,200)
        self.assertTrue(page.context['use_crm_shell'])
        self.assertContains(page,'id="crmSidebar"')
        self.assertContains(page,'Networking')
        self.assertContains(page,'href="/academy/#dashboard"')
        self.assertContains(page,'Back to Dashboard')
        academy=self.client.get('/academy/')
        self.assertFalse(any(item['url']=='/find-smes/' for item in academy.context['academy_tools']))
        self.assertContains(academy,'data-href="/find-smes/"',count=1)

    def test_filters_search_multiple_selections_and_map_bounds(self):
        filters=self.client.get(BASE+'filters').json()
        self.assertEqual(filters['total'],3)
        self.assertEqual(filters['counts']['Gauteng']['Restaurants & Takeaways'],1)
        self.assertEqual(self.client.get(BASE+'businesses?service=Restaurants+%26+Takeaways&service=Health+%26+Pharmacy').json()['count'],2)
        self.assertEqual(self.client.get(BASE+'businesses?q=clinic').json()['count'],1)
        found=self.client.get(BASE+'businesses?bbox=-25.755,28,-25.745,29').json()
        self.assertEqual([row['name'] for row in found['businesses']],['Shared Coffee'])

    def test_admin_csv_upload_is_database_backed_deduplicated_and_shared(self):
        text='name,coordinates,location\nPrivate Coffee,"-25.75000,28.20000",Test address\nShared Coffee,"-25.75000,28.20000",Already shared\nInvalid,"nan,28",Invalid\nOutside,"0,0",Outside\n'
        first=self.upload(text)
        self.assertEqual(first.status_code,200,first.content)
        self.assertEqual(first.json(),{'added':1,'rejected':2,'total':4})
        self.assertEqual(self.upload(text).json()['added'],0)
        listing=BusinessListing.objects.get(entry_type='import')
        self.assertIsNone(listing.company_id)
        self.assertEqual(listing.province,'Gauteng')
        self.assertEqual(listing.service,'Restaurants & Takeaways')
        self.assertEqual(listing.uploaded_by,self.owner)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(BASE+'businesses?q=Private').json()['count'],1)
        self.assertEqual(self.client.get(BASE+'filters').json()['total'],4)

    def test_old_coordinate_format_and_bad_csv_errors(self):
        response=self.upload('name,latitude,longitude,province,service\nWorkshop,-26.1,28.2,Gauteng,Custom service\n')
        self.assertEqual(response.json()['added'],1)
        self.assertEqual(BusinessListing.objects.get(entry_type='import').service,'Custom service')
        self.assertEqual(self.upload('invalid,columns\nx,y\n').status_code,400)
        self.assertEqual(self.client.post(BASE+'upload',{}).status_code,400)

    def test_nearby_is_sorted_and_invalid_coordinates_fail_without_provider_calls(self):
        result=self.client.get(BASE+'nearby?lat=-25.75&lon=28.2&radius_km=5').json()
        self.assertEqual([row['name'] for row in result['businesses']],['Shared Coffee','Shared Clinic'])
        self.assertEqual(result['businesses'][0]['distance_km'],0)
        for path in ['nearby?lat=nan&lon=28&radius_km=5','route?from_lat=nan&from_lon=28&to_lat=-25&to_lon=28','afrigis/nearby?lat=nan&lon=28']:
            self.assertEqual(self.client.get(BASE+path).status_code,400)

    def test_template_download_and_tool_access(self):
        result=self.client.get(BASE+'template.csv')
        self.assertEqual(result.status_code,200)
        self.assertIn('attachment',result['Content-Disposition'])
        self.assertEqual(next(csv.DictReader(io.StringIO(result.content.decode())))['name'],'Example Coffee Shop')
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(BASE+'filters').status_code,200)
        self.assertEqual(self.upload('name,coordinates\nTest,"-25,28"\n').status_code,403)
        UserToolAccess.objects.create(company=self.alpha,user=self.viewer,tool='find_smes',level='none',granted_by=self.owner)
        self.assertEqual(self.client.get(BASE+'filters').status_code,403)
        self.assertEqual(self.client.get('/academy/').context['networking_navigation'],[])
        self.client.logout()
        self.assertEqual(self.client.get('/find-smes/').status_code,302)

    def test_business_owner_can_publish_gps_entry_but_cannot_bulk_import(self):
        self.client.force_login(self.other)
        self.assertEqual(self.upload('name,coordinates\nTest,"-25,28"\n').status_code,403)
        payload={'name':'Beta Registered Business','latitude':-25.752,'longitude':28.202,'province':'Gauteng','service':'Clothing & Retail','location':'Company-submitted address','gps_accuracy_m':12}
        response=self.client.post(BASE+'my-business',payload,content_type='application/json')
        self.assertEqual(response.status_code,201,response.content)
        row=BusinessListing.objects.get(entry_type='registration')
        self.assertEqual(row.company_id,self.beta.pk)
        self.assertEqual(row.precision,'GPS (business-submitted)')
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(BASE+'businesses?q=Beta+Registered').json()['count'],1)
        self.assertFalse(self.client.get(BASE+'my-business').json()['exists'])
        self.assertEqual(self.client.get(BASE+'nearby?lat=-25.752&lon=28.202&radius_km=1').json()['businesses'][0]['name'],'Beta Registered Business')
        self.client.force_login(self.other)
        response=self.client.post(BASE+'my-business',{**payload,'name':'Beta Updated'},content_type='application/json')
        self.assertEqual(response.status_code,200)
        self.assertEqual(BusinessListing.objects.filter(entry_type='registration',company=self.beta).count(),1)
        attack=self.client.post(BASE+'my-business',{**payload,'company_id':self.alpha.pk},content_type='application/json')
        self.assertEqual(attack.status_code,400)

    def test_registration_requires_valid_sa_location_and_write_access(self):
        payload={'name':'Example','latitude':float('nan'),'longitude':28,'province':'Gauteng','service':'Other'}
        # Valid JSON transport must not contain NaN; string input still validates server-side.
        payload['latitude']='nan'
        self.assertEqual(self.client.post(BASE+'my-business',payload,content_type='application/json').status_code,400)
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get('/find-smes/my-business/').status_code,200)
        self.assertFalse(self.client.get(BASE+'my-business').json()['can_register'])
        self.assertEqual(self.client.post(BASE+'my-business',{**payload,'latitude':-25.75},content_type='application/json').status_code,403)

    @patch('functionalities.find_smes.services._polite')
    @patch('functionalities.find_smes.services.requests.get')
    def test_destination_search_retains_local_and_osm_results(self,get,polite):
        get.return_value=Mock(status_code=200,json=Mock(return_value=[{'name':'Coffee Square','display_name':'Coffee Square, Pretoria','lat':'-25.74','lon':'28.2'}]))
        response=self.client.get(BASE+'geocode?q=Shared+Coffee')
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()['results'][0]['source'],'Your SMEs')
        self.assertEqual(response.json()['results'][1]['source'],'OpenStreetMap')
        self.client.get(BASE+'geocode?q=Shared+Coffee')
        self.assertEqual(get.call_count,1)

    @patch('functionalities.find_smes.services.provider')
    def test_afrigis_summaries_and_address_enrichment_are_preserved(self,provider):
        provider.return_value={'result':[{'company_info':{'enterprise_uid':'uid','business_info':{'enterprise_name':'Example Pty','registration_number':'reg','enterprise_status':'Active','registered_address_info':{'formatted_address':'Pretoria','location':{'lat':-25.75,'lng':28.2},'confidence':{'description':'Street'}}}}}]}
        summary=self.client.get(BASE+'afrigis/nearby?lat=-25.75&lon=28.2&radius=2000').json()['businesses'][0]
        self.assertEqual(summary['registration_number'],'reg')
        detail=self.client.get(BASE+'afrigis/details?registration_number=reg').json()['businesses'][0]
        self.assertEqual(detail['address'],'Pretoria')
        self.assertEqual(detail['latitude'],-25.75)

    @patch('functionalities.find_smes.services._route_valhalla')
    def test_route_geometry_and_no_route_errors(self,route):
        route.return_value={'coords':[[-25.75,28.2],[-25.76,28.2]],'distance_km':1.1,'duration_min':3,'steps':[{'text':'Continue south','distance_km':1.1,'lat':-25.75,'lon':28.2}],'provider':'Valhalla (OpenStreetMap)'}
        response=self.client.get(BASE+'route?from_lat=-25.75&from_lon=28.2&to_lat=-25.76&to_lon=28.2&mode=walk')
        self.assertEqual(response.json()['coords'][1],[-25.76,28.2])
        route.side_effect=LookupError('No route found')
        self.assertEqual(self.client.get(BASE+'route?from_lat=-25.75&from_lon=28.2&to_lat=-25.76&to_lon=28.2').status_code,404)

    @patch('functionalities.find_smes.providers.requests.post')
    def test_encrypted_credentials_and_token_cache_are_company_scoped(self,post):
        cache.clear()
        for company,suffix in [(self.alpha,'a'),(self.beta,'b')]:
            values={'AFRIGIS_API_KEY':'private-api-'+suffix,'AFRIGIS_CLIENT_ID':'client-'+suffix,'AFRIGIS_CLIENT_SECRET':'secret-'+suffix}
            CompanyIntegration.objects.create(company=company,provider='sme_finder',encrypted_settings=encrypt_values(company.pk,'sme_finder',values))
        post.side_effect=[Mock(json=Mock(return_value={'access_token':'token-a','expires_in':3600})),Mock(json=Mock(return_value={'access_token':'token-b','expires_in':3600}))]
        with company_context(self.alpha):
            self.assertEqual(token(),'token-a');self.assertEqual(token(),'token-a')
        with company_context(self.beta):self.assertEqual(token(),'token-b')
        self.assertEqual(post.call_count,2)
        status=self.client.get(BASE+'afrigis/status')
        self.assertTrue(status.json()['configured'])
        self.assertNotIn('private-api',status.content.decode())
