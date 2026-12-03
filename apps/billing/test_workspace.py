import json
from decimal import Decimal
from django.test import TestCase,Client
from django.utils import timezone
from rest_framework.authtoken.models import Token
from apps.accounts.models import User,UserToolAccess
from apps.accounts.test_helpers import verified_user
from apps.companies.models import Company
from apps.companies.tenancy import company_context
from apps.clients.models import Client as Customer
from apps.accounting.models import Account,JournalEntry
from .models import Invoice,InvoiceLine,Payment


class InvoiceWorkspaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a=Company.objects.create(name='Invoice Alpha',slug='invoice-alpha')
        cls.b=Company.objects.create(name='Invoice Bravo',slug='invoice-bravo')
        with company_context(cls.a):
            cls.admin=verified_user(User.objects,username='admin',role='admin')
            cls.staff=verified_user(User.objects,username='staff')
            cls.customer=Customer.objects.create(name='Existing CRM customer')
            for code,role,kind in [('1000','bank','asset'),('1100','accounts_receivable','asset'),('4000','sales_revenue','revenue'),('2100','output_vat','liability')]:
                Account.objects.create(code=code,name=role,system_role=role,account_type=kind)
        with company_context(cls.b):
            cls.other=verified_user(User.objects,username='admin',role='admin')
            cls.foreign=Customer.objects.create(name='BRAVO SECRET')
            cls.foreign_invoice=Invoice.objects.create(client=cls.foreign,created_by=cls.other,due_date=timezone.localdate())

    def setUp(self):self.client.force_login(self.admin)

    def post(self,path,payload):return self.client.post('/billing/api/'+path,data=json.dumps(payload),content_type='application/json')

    def payload(self,**extra):
        result={'customer':self.customer.pk,'issue_date':timezone.localdate().isoformat(),'due_date':timezone.localdate().isoformat(),
            'status':'Draft','tax_rate':'15','discount':'10','banking':'Alpha payment details','terms':'Due now',
            'items':[{'description':'Consulting','quantity':'2','unit_price':'100'}]}
        result.update(extra);return result

    def test_source_workspace_reads_existing_suite_customers_and_shared_canonical_invoices(self):
        page=self.client.get('/billing/')
        self.assertContains(page,'class="shell"');self.assertContains(page,'class="side"')
        self.assertContains(page,'sme/invoicing/app.css');self.assertContains(page,'Back to Business Tools')
        self.assertNotContains(page,'BRAVO SECRET')
        data=self.client.get('/billing/api/state/').json()
        self.assertIn(self.customer.pk,[c['id'] for c in data['customers']])
        created=self.post('invoices/',self.payload())
        self.assertEqual(created.status_code,201,created.content)
        self.assertEqual(self.client.get(f"/api/v1/invoices/{created.json()['id']}/").json()['total'],'220.00')

    def test_company_isolation_on_state_details_print_actions_and_relationships(self):
        for route in ['state/',f'customers/{self.foreign.pk}/',f'invoices/{self.foreign_invoice.pk}/']:
            response=self.client.get('/billing/api/'+route+'?company=invoice-bravo')
            self.assertNotContains(response,'BRAVO SECRET',status_code=200 if route=='state/' else 404)
        self.assertEqual(self.client.get(f'/billing/invoices/{self.foreign_invoice.pk}/print/').status_code,404)
        self.assertEqual(self.post(f'invoices/{self.foreign_invoice.pk}/sent/',{}).status_code,404)
        self.assertEqual(self.post('invoices/',self.payload(customer=self.foreign.pk)).status_code,400)
        self.assertEqual(self.post('payments/',{'invoice':self.foreign_invoice.pk,'amount':'1','payment_date':timezone.localdate().isoformat(),'payment_method':'Cash'}).status_code,404)

    def test_discount_issue_payments_and_balanced_ledger(self):
        result=self.post('invoices/',self.payload(status='Unpaid'))
        self.assertEqual(result.status_code,201,result.content)
        invoice=Invoice.all_companies.get(pk=result.json()['id'])
        self.assertEqual(invoice.total,Decimal('220'))
        with company_context(self.a):
            entry=JournalEntry.objects.get(source_type='invoice',source_id=invoice.pk)
            self.assertEqual(entry.total_debit,entry.total_credit)
        payment={'invoice':invoice.pk,'amount':'20','payment_date':timezone.localdate().isoformat(),'payment_method':'EFT','reference':'PART'}
        self.assertEqual(self.post('payments/',payment).status_code,201)
        invoice.refresh_from_db();self.assertEqual(invoice.balance_due,Decimal('200'))
        self.assertEqual(self.post('payments/',{**payment,'amount':'201'}).status_code,400)
        self.assertEqual(self.post('payments/',{**payment,'amount':'200'}).status_code,201)
        invoice.refresh_from_db();self.assertEqual(invoice.status,Invoice.Status.PAID)
        self.assertEqual(self.post(f'invoices/{invoice.pk}/cancel/',{}).status_code,400)
        self.assertEqual(self.client.delete(f'/billing/api/invoices/{invoice.pk}/').status_code,400)

    def test_draft_edit_duplicate_issue_and_cancel_reverse_ledger(self):
        first=self.post('invoices/',self.payload()).json()
        self.assertEqual(self.post(f"invoices/{first['id']}/",self.payload(notes='Edited')).status_code,200)
        duplicate=self.post(f"invoices/{first['id']}/duplicate/",{}).json()
        self.assertNotEqual(duplicate['number'],first['number'])
        issued=self.post(f"invoices/{first['id']}/sent/",{})
        self.assertEqual(issued.status_code,200,issued.content)
        self.assertEqual(self.post(f"invoices/{first['id']}/",self.payload()).status_code,400)
        cancelled=self.post(f"invoices/{first['id']}/cancel/",{})
        self.assertEqual(cancelled.status_code,200,cancelled.content)
        self.assertEqual(cancelled.json()['status'],'Cancelled')
        with company_context(self.a):
            self.assertEqual(JournalEntry.objects.get(source_type='invoice',source_id=first['id']).status,'reversed')

    def test_server_totals_ignore_tampering_validate_dates_and_rollback_bad_items(self):
        before=Invoice.all_companies.filter(company=self.a).count()
        self.assertEqual(self.post('invoices/',self.payload(items=[{'description':'bad','quantity':'-1','unit_price':'10'}])).status_code,400)
        self.assertEqual(self.post('invoices/',self.payload(due_date='2000-01-01')).status_code,400)
        self.assertEqual(self.post('invoices/',self.payload(discount='9999')).status_code,400)
        self.assertEqual(Invoice.all_companies.filter(company=self.a).count(),before)
        result=self.post('invoices/',self.payload(total='1',company=self.b.pk))
        self.assertEqual(result.status_code,201,result.content)
        self.assertEqual(result.json()['total'],'220.00')

    def test_expenses_default_deny_and_explicit_tool_access_required(self):
        self.client.force_login(self.staff)
        for route in ['/expenses/','/api/v1/expenses/','/api/expense-categories/']:
            self.assertEqual(self.client.get(route).status_code,403)
        token=Token.objects.create(user=self.staff)
        self.assertEqual(Client(HTTP_AUTHORIZATION='Token '+token.key).get('/api/v1/expenses/').status_code,403)
        with company_context(self.a):UserToolAccess.objects.create(user=self.staff,tool='expenses',level='manage',granted_by=self.admin)
        self.assertEqual(self.client.get('/expenses/').status_code,200)

    def test_view_only_and_none_cannot_write_or_bypass_customer_and_profile_routes(self):
        with company_context(self.a):grant=UserToolAccess.objects.create(user=self.staff,tool='billing',level='view',granted_by=self.admin)
        self.client.force_login(self.staff)
        self.assertContains(self.client.get('/billing/'),'"canManage": false')
        self.assertEqual(self.client.get('/billing/api/state/').status_code,200)
        for path in ['customers/','invoices/','profile/','settings/','payments/']:
            self.assertEqual(self.post(path,{}).status_code,403)
        with company_context(self.a):grant.level='none';grant.save()
        self.assertEqual(self.client.get('/billing/').status_code,403)
        self.assertEqual(self.client.get('/billing/api/state/').status_code,403)

    def test_csrf_and_anonymous_access_are_guarded(self):
        browser=Client(enforce_csrf_checks=True);browser.force_login(self.admin)
        self.assertEqual(browser.post('/billing/api/invoices/',data=json.dumps(self.payload()),content_type='application/json').status_code,403)
        for route in ['/billing/','/billing/api/state/','/expenses/']:
            self.assertEqual(Client().get(route).status_code,302)

    def test_customer_crm_sync_settings_and_report_filters(self):
        result=self.post('customers/',{'name':'Jane','company_name':'New Client Ltd','email':'jane@example.test'})
        self.assertEqual(result.status_code,201,result.content)
        self.assertEqual(Customer.all_companies.get(pk=result.json()['id']).name,'New Client Ltd')
        settings={'invoice_prefix':'ALPHA','next_invoice_number':50,'default_currency':'ZAR','default_tax_rate':'15','payment_terms':'30 days'}
        self.assertEqual(self.post('settings/',settings).status_code,200)
        invoice=self.post('invoices/',self.payload(status='Unpaid')).json()
        self.assertEqual(invoice['number'],'ALPHA-000050')
        self.assertEqual(self.post('settings/',{**settings,'next_invoice_number':1}).status_code,400)
        self.assertEqual(self.post('settings/',{**settings,'next_invoice_number':60,'default_currency':'USD'}).status_code,400)
        report=self.client.get('/billing/api/reports/').json();self.assertEqual(report['invoiced'],'220.00')
        self.assertEqual(self.client.get('/billing/api/reports/?start=2026-12-31&end=2026-01-01').status_code,400)
        printed=self.client.get(f"/billing/invoices/{invoice['id']}/print/")
        self.assertContains(printed,invoice['number']);self.assertContains(printed,'Existing CRM customer')

    def test_mixed_legacy_currencies_are_not_added_into_misleading_totals(self):
        self.client.get('/billing/api/state/')  # Establish the company's ZAR reporting currency.
        with company_context(self.a):
            other=Invoice.objects.create(client=self.customer,created_by=self.admin,currency='USD',status='issued',due_date=timezone.localdate())
            InvoiceLine.objects.create(invoice=other,description='USD legacy invoice',quantity=1,unit_price=100,tax_rate=0)
        state=self.client.get('/billing/api/state/').json()
        self.assertEqual(state['summary']['currency'],'ZAR')
        self.assertEqual(state['summary']['excluded_currencies'],1)
        self.assertEqual(state['summary']['invoiced'],'0.00')
        self.assertIn(other.pk,[row['id'] for row in state['invoices']])

    def test_billing_profile_is_company_specific_and_rejects_unsafe_logo_upload(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        response=self.client.post('/billing/api/profile/',{'business_name':'Alpha Billing Identity',
            'email':'billing-alpha@example.test','bank_name':'UAT bank','company':self.b.pk})
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(self.client.get('/billing/api/state/').json()['profile']['name'],'Alpha Billing Identity')
        other=Client();other.force_login(self.other)
        self.assertEqual(other.get('/billing/api/state/').json()['profile']['name'],'Invoice Bravo')
        response=self.client.post('/billing/api/profile/',{'business_name':'Alpha Billing Identity',
            'logo':SimpleUploadedFile('unsafe.svg',b'<svg xmlns="http://www.w3.org/2000/svg"/>',content_type='image/svg+xml')})
        self.assertEqual(response.status_code,400)
