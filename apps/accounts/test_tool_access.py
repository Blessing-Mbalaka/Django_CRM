from datetime import date
from django.test import TestCase, Client, override_settings
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient
from rest_framework.authtoken.models import Token
from apps.companies.models import Company
from apps.companies.tenancy import company_context
from .models import User, UserToolAccess, ToolAccessAudit
from .test_helpers import verified_user
from .access_policy import TOOLS, tool_level


class IndividualToolAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a=Company.objects.create(name='Access Alpha',slug='access-alpha')
        cls.b=Company.objects.create(name='Access Bravo',slug='access-bravo')
        with company_context(cls.a):
            cls.admin=verified_user(User.objects,username='admin',role='admin')
            cls.staff=verified_user(User.objects,username='employee',role='staff')
        with company_context(cls.b):
            cls.other=verified_user(User.objects,username='employee',role='staff')

    def grant(self,tool,level='manage',user=None):
        user=user or self.staff
        with company_context(user.company_id):
            UserToolAccess.objects.update_or_create(user=user,tool=tool,defaults={'level':level,'granted_by':self.admin})

    def test_company_admin_can_save_several_independent_grants_with_audit(self):
        self.client.force_login(self.admin)
        values={key:'default' for key in TOOLS}
        values.update(marketing='manage',tasks='view',accounting='view',payroll='none')
        response=self.client.post(f'/accounts/team/{self.staff.pk}/tools/',values)
        self.assertEqual(response.status_code,302)
        self.assertEqual(tool_level(self.staff,'marketing'),'manage')
        self.assertEqual(tool_level(self.staff,'accounting'),'view')
        self.assertEqual(tool_level(self.staff,'tasks'),'view')
        self.assertEqual(tool_level(self.staff,'payroll'),'none')
        self.staff.refresh_from_db();self.assertEqual(self.staff.role,'staff')
        self.assertEqual(ToolAccessAudit.all_companies.filter(user=self.staff).count(),4)
        self.assertEqual(tool_level(self.other,'marketing'),'view')
        self.assertEqual(tool_level(self.other,'accounting'),'none')

    def test_no_self_promotion_cross_company_grants_or_csrf_bypass(self):
        for actor,target in [(self.staff,self.staff),(self.admin,self.admin),(self.admin,self.other)]:
            self.client.force_login(actor)
            self.assertIn(self.client.post(f'/accounts/team/{target.pk}/tools/',{}).status_code,[403,404])
        browser=Client(enforce_csrf_checks=True);browser.force_login(self.admin)
        self.assertEqual(browser.post(f'/accounts/team/{self.staff.pk}/tools/',{}).status_code,403)
        self.assertFalse(UserToolAccess.all_companies.exists())

    def test_every_tool_view_grant_reads_but_cannot_write_then_none_denies(self):
        from apps.api.urls import router
        api=APIClient();api.force_authenticate(self.staff)
        for tool in TOOLS:
            self.grant(tool,'view')
            for prefix,viewset,_ in router.registry:
                if viewset.__module__.split('.')[1] != tool:continue
                for version in ['/api/','/api/v1/']:
                    with self.subTest(tool=tool,path=prefix,version=version):
                        self.assertEqual(api.get(version+prefix+'/').status_code,200)
                        self.assertEqual(api.post(version+prefix+'/',{},format='json').status_code,403)
            self.grant(tool,'none')
            for prefix,viewset,_ in router.registry:
                if viewset.__module__.split('.')[1] == tool:
                    self.assertEqual(api.get('/api/v1/'+prefix+'/').status_code,403)

    def test_staff_marketing_manage_campaign_and_preview_are_real(self):
        self.grant('marketing')
        browser=Client();browser.force_login(self.staff)
        page=browser.get('/growth/')
        self.assertContains(page,'"canManage": true')
        campaign=browser.post('/api/v1/marketing/campaigns/',{'name':'Employee marketing campaign','start_date':'2026-11-17','end_date':'2026-12-17'})
        self.assertEqual(campaign.status_code,201,campaign.content)
        record=campaign.json()['id']
        self.assertEqual(browser.patch(f'/api/v1/marketing/campaigns/{record}/',data='{"objective":"Employee edited this"}',content_type='application/json').status_code,200)
        self.assertEqual(browser.get(f'/api/v1/marketing/campaigns/{record}/').json()['objective'],'Employee edited this')
        self.assertEqual(browser.get('/api/v1/accounts/').status_code,403)
        self.assertEqual(browser.get('/payroll/').status_code,403)
        self.assertEqual(browser.get('/accounts/team/').status_code,403)

    def test_marketing_delegation_applies_to_preview_and_service_queue(self):
        from django.core.exceptions import PermissionDenied
        from functionalities.marketing.dispatch import queue_message
        self.grant('marketing')
        browser=Client();browser.force_login(self.staff)
        self.assertEqual(browser.post('/api/v1/marketing/workspace/preview/',{'subject':'Preview','body':'No delivery'}).status_code,200)
        with company_context(self.a):
            message=queue_message(channel='email',actor=self.staff,destination='preview@example.test',subject='Preview',body='Draft only')
        self.assertEqual(message.status,'draft')
        self.grant('marketing','view')
        self.assertEqual(browser.post('/api/v1/marketing/workspace/preview/',{'subject':'Denied'}).status_code,403)
        with self.assertRaises(PermissionDenied):
            queue_message(channel='email',actor=self.staff,destination='preview@example.test',subject='Denied',body='No delivery')

    def test_accounting_manage_does_not_grant_payroll_or_other_company_data(self):
        self.grant('accounting')
        browser=Client();browser.force_login(self.staff)
        ids=[]
        for code,name,kind in [('1000','Bank','asset'),('4000','Revenue','revenue')]:
            result=browser.post('/api/v1/accounts/',{'code':code,'name':name,'account_type':kind})
            self.assertEqual(result.status_code,201,result.content);ids.append(result.json()['id'])
        result=browser.post('/api/v1/journals/',data=__import__('json').dumps({'date':'2026-11-17','description':'Delegated accounting journal','lines':[{'account':ids[0],'debit':'100','credit':'0'},{'account':ids[1],'debit':'0','credit':'100'}]}),content_type='application/json')
        self.assertEqual(result.status_code,201,result.content)
        self.assertEqual(browser.post(f"/api/v1/journals/{result.json()['id']}/post/").status_code,200)
        self.assertEqual(browser.get('/api/v1/accounting/reports/trial-balance/').status_code,200)
        self.assertEqual(browser.get('/api/v1/pay-runs/').status_code,403)
        with company_context(self.b):
            from apps.accounting.models import Account
            foreign=Account.objects.create(code='SECRET',name='Foreign bank',account_type='asset')
        self.assertEqual(browser.get(f'/api/v1/accounts/{foreign.pk}/?company=access-bravo').status_code,404)

    def test_revocation_affects_existing_session_and_token_without_relogin(self):
        self.grant('marketing')
        browser=Client();browser.force_login(self.staff)
        token=Token.objects.create(user=self.staff)
        api=Client(HTTP_AUTHORIZATION='Token '+token.key)
        self.assertEqual(api.get('/api/v1/marketing/campaigns/').status_code,200)
        self.grant('marketing','none')
        self.assertEqual(browser.get('/growth/').status_code,403)
        self.assertEqual(api.get('/api/v1/marketing/campaigns/').status_code,403)
        self.grant('marketing','view')
        self.assertEqual(api.get('/api/v1/marketing/campaigns/').status_code,200)
        self.assertEqual(api.post('/api/v1/marketing/campaigns/',{}).status_code,403)

    def test_new_company_singletons_edit_own_record_ids_and_dropdowns_work(self):
        self.grant('inventory');self.grant('marketing');self.grant('payroll')
        browser=Client();browser.force_login(self.staff)
        for route,field,value in [('marketing/brand-kit','business_name','Alpha branding'),('inventory-settings','business_name','Alpha inventory')]:
            result=browser.get('/api/v1/'+route+'/').json()['results']
            self.assertEqual(len(result),1)
            pk=result[0]['id']
            response=browser.patch(f'/api/v1/{route}/{pk}/',data=__import__('json').dumps({field:value}),content_type='application/json')
            self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(browser.get('/api/v1/inventory/supplier-options/').status_code,200)
        self.assertEqual(browser.get('/api/v1/payroll-employees/user-options/').status_code,200)
        self.assertEqual(browser.get('/api/v1/users/').status_code,403)
        self.assertEqual(browser.get('/api/v1/suppliers/').status_code,403)

    def test_financial_reference_choices_work_without_unrelated_tool_access(self):
        browser=Client();browser.force_login(self.staff)
        self.grant('clients','none');self.grant('inventory','none');self.grant('products','none')
        for tool,route in [('billing','invoices/client-options/'),('sales','sales-orders/reference-options/'),('purchasing','purchase-orders/reference-options/')]:
            self.grant(tool,'view')
            self.assertEqual(browser.get('/api/v1/'+route).status_code,200)
            self.grant(tool,'none')
            self.assertEqual(browser.get('/api/v1/'+route).status_code,403)
        for route in ['clients/','products/','stock-locations/']:
            self.assertEqual(browser.get('/api/v1/'+route).status_code,403)


class ProjectCollaborationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.company=Company.objects.create(name='Project checks',slug='project-checks')
        with company_context(cls.company):
            cls.owner=verified_user(User.objects,username='owner',role='admin')
            cls.one=verified_user(User.objects,username='one')
            cls.two=verified_user(User.objects,username='two')
            cls.outsider=verified_user(User.objects,username='outsider')

    def setUp(self):
        self.browser=Client();self.browser.force_login(self.owner)
        self.board=self.browser.post('/api/v1/task-boards/',{'name':'Team delivery'}).json()
        response=self.browser.post('/api/v1/projects/',data=__import__('json').dumps({'board':self.board['id'],'name':'Shared launch','assignees':[self.one.pk,self.two.pk],'subtasks':['Draft','Review']}),content_type='application/json')
        self.assertEqual(response.status_code,201,response.content);self.project=response.json()

    def test_two_assignees_move_comment_and_read_same_subtasks_but_cannot_edit_project(self):
        card=self.project['kanban_task']
        comments=[]
        for user in [self.one,self.two]:
            browser=Client();browser.force_login(user)
            self.assertEqual(browser.get(f'/api/v1/projects/{self.project["id"]}/').status_code,200)
            self.assertEqual(browser.patch(f'/api/v1/projects/{self.project["id"]}/',data='{"name":"Hijacked"}',content_type='application/json').status_code,404)
            child=self.project['subtask_details'][0]['id']
            moved=browser.post(f'/api/v1/tasks/{child}/move/',{'column':self.board['columns'][-1]['id'],'position':0})
            self.assertEqual(moved.status_code,200,moved.content)
            result=browser.post('/api/v1/task-comments/',{'task':card,'body':user.username+' comment'})
            self.assertEqual(result.status_code,201,result.content);comments.append(result.json()['id'])
        browser=Client();browser.force_login(self.two)
        self.assertEqual(browser.delete(f'/api/v1/task-comments/{comments[0]}/').status_code,403)
        self.assertEqual(browser.delete(f'/api/v1/task-comments/{comments[1]}/').status_code,204)
        browser.force_login(self.outsider)
        self.assertEqual(browser.get(f'/api/v1/projects/{self.project["id"]}/').status_code,404)
        self.assertEqual(browser.post('/api/v1/task-comments/',{'task':card,'body':'intrusion'}).status_code,400)

    def test_project_edit_synchronises_shared_card_and_view_only_does_not_create_board(self):
        result=self.browser.patch(f'/api/v1/projects/{self.project["id"]}/',data='{"name":"Updated launch","due_date":"2026-12-30"}',content_type='application/json')
        self.assertEqual(result.status_code,200,result.content)
        card=self.browser.get(f'/api/v1/tasks/{self.project["kanban_task"]}/').json()
        self.assertEqual(card['title'],'Updated launch');self.assertEqual(card['due_date'],'2026-12-30')
        with company_context(self.company):
            UserToolAccess.objects.create(user=self.outsider,granted_by=self.owner,tool='tasks',level='view')
        browser=Client();browser.force_login(self.outsider)
        self.assertContains(browser.get('/tasks/'),'"canManage": false')
        self.assertEqual(browser.post('/api/v1/task-boards/',{'name':'Not allowed'}).status_code,403)

    def test_attachment_permissions_and_direct_media_cannot_bypass_revocation(self):
        import tempfile
        from apps.tasks.models import TaskAttachment
        with tempfile.TemporaryDirectory() as root, override_settings(MEDIA_ROOT=root):
            uploaded=self.browser.post('/api/v1/task-attachments/',{'task':self.project['kanban_task'],
                'file':SimpleUploadedFile('notes.txt',b'Project notes',content_type='text/plain')})
            self.assertEqual(uploaded.status_code,201,uploaded.content)
            attachment=TaskAttachment.all_companies.get(pk=uploaded.json()['id'])
            employee=Client();employee.force_login(self.two)
            response=employee.get(attachment.file.url)
            self.assertEqual(response.status_code,200);response.close()
            self.assertEqual(employee.delete(f'/api/v1/task-attachments/{attachment.pk}/').status_code,403)
            stranger=Client();stranger.force_login(self.outsider)
            self.assertEqual(stranger.get(attachment.file.url).status_code,404)
            with company_context(self.company):
                UserToolAccess.objects.create(user=self.two,granted_by=self.owner,tool='tasks',level='none')
            self.assertEqual(employee.get(attachment.file.url).status_code,404)
            self.assertEqual(employee.get(uploaded.json()['download_url']).status_code,403)
