"""The original Invoice frontend contract, backed by the suite's canonical data."""
import json
from decimal import Decimal
from functools import wraps
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.db.models.deletion import ProtectedError
from django.http import JsonResponse, FileResponse, Http404
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from apps.accounts.access_policy import can_access_app,can_manage_tool
from apps.clients.models import Client
from apps.companies.models import Company
from .models import BillingCustomer,Invoice,Payment,NumberSequence
from .workspace_forms import CustomerForm,ProfileForm,SettingsForm,DateFilterForm
from .workspace_services import checked,profile_for,save_workspace_invoice,workspace_payment,cancel_invoice


def api(methods):
    def decorate(view):
        @login_required
        @require_http_methods(methods)
        @wraps(view)
        def wrapped(request,*args,**kwargs):
            if not can_access_app(request.user,'billing',request.method):
                return JsonResponse({'errors':['Your company administrator has not granted this invoicing action.']},status=403)
            try:
                data={}
                if request.content_type=='application/json' and request.body:
                    data=json.loads(request.body)
                    if not isinstance(data,dict):raise ValidationError('Expected a JSON object.')
                    if any(isinstance(v,(dict,list)) for k,v in data.items() if k!='items'):
                        raise ValidationError('Form fields must contain single values.')
                return view(request,data,*args,**kwargs)
            except (ValidationError,json.JSONDecodeError,UnicodeDecodeError,ValueError) as exc:
                errors=getattr(exc,'message_dict',None) or getattr(exc,'messages',[str(exc)])
                return JsonResponse({'errors':errors},status=400)
            except ProtectedError:
                return JsonResponse({'errors':['This record is part of the financial history and cannot be deleted.']},status=400)
        return wrapped
    return decorate


def customer_details(client):
    contact=client.marketing_contacts.filter(is_active=True).first()
    return BillingCustomer.objects.get_or_create(client=client,defaults={'name':client.name[:160],
        'company_name':client.name[:160],'email':contact.email if contact else '',
        'phone':contact.mobile_number if contact else ''})[0]


def customer_data(c):
    return {'id':c.client_id,'name':c.name,'business':c.client.name,'email':c.email,'phone':c.phone,
            'address':c.address,'vat_number':c.vat_number,'notes':c.notes}


def invoice_status(i):
    if i.status==Invoice.Status.DRAFT:return 'Draft'
    if i.status==Invoice.Status.VOID:return 'Cancelled'
    if i.balance_due==0:return 'Paid'
    return 'Overdue' if i.due_date<timezone.localdate() else 'Unpaid'


def invoice_data(i):
    lines=list(i.lines.all())
    return {'id':i.pk,'customer':i.client_id,'number':i.number or f'Draft #{i.pk}',
        'date':i.issue_date,'due':i.due_date,'status':invoice_status(i),'currency':i.currency,
        'subtotal':i.subtotal,'taxRate':lines[0].tax_rate if lines else 0,'tax':i.tax_total,
        'discount':i.discount,'total':i.total,'amount_paid':i.amount_paid,'balance_due':i.balance_due,
        'banking':i.banking,'notes':i.notes,'terms':i.terms,
        'items':[{'description':x.description,'quantity':x.quantity,'price':x.unit_price,'line_total':x.net_amount} for x in lines]}


def payment_data(p):
    return {'id':p.pk,'invoice':p.invoice_id,'amount':p.amount,'date':p.paid_on,
            'method':p.payment_method,'reference':p.reference,'notes':p.notes}


def report_data(invoices,payments,currency=None):
    excluded=sum(i.currency!=currency for i in invoices) if currency else 0
    if currency:
        invoices=[i for i in invoices if i.currency==currency]
        payments=[p for p in payments if p.invoice.currency==currency]
    active=[i for i in invoices if i.status not in (Invoice.Status.DRAFT,Invoice.Status.VOID)]
    total=lambda values:sum(values,Decimal('0.00'))
    monthly={}
    for p in payments:
        key=p.paid_on.strftime('%Y-%m');monthly[key]=monthly.get(key,Decimal('0'))+p.amount
    customer_totals={}
    for invoice in active:
        customer_totals[invoice.client.name]=customer_totals.get(invoice.client.name,Decimal('0'))+invoice.total
    return {'invoice_count':len(invoices),'payment_count':len(payments),'currency':currency,'excluded_currencies':excluded,
        'counts':{s:sum(invoice_status(i)==s for i in invoices) for s in ['Draft','Unpaid','Paid','Overdue','Cancelled']},
        'invoiced':total(i.total for i in active),'received':total(p.amount for p in payments),
        'outstanding':total(i.balance_due for i in active),
        'overdue':total(i.balance_due for i in active if invoice_status(i)=='Overdue'),
        'monthly':[{'month':k,'amount':v} for k,v in sorted(monthly.items())],
        'top_customers':sorted([{'name':k,'total':v} for k,v in customer_totals.items()],key=lambda v:v['total'],reverse=True)[:5]}


def state_data(request):
    profile=profile_for(request.company)
    seq,_=NumberSequence.objects.get_or_create(key='invoice',defaults={'prefix':'INV'})
    invoices=list(Invoice.objects.select_related('client').prefetch_related('lines').order_by('pk'))
    payments=list(Payment.objects.select_related('invoice__client').order_by('pk'))
    customers=[customer_details(c) for c in Client.objects.all()]
    return {'customers':[customer_data(c) for c in customers], 'invoices':[invoice_data(i) for i in invoices],
        'payments':[payment_data(p) for p in payments],
        'profile':{'name':profile.business_name,'registration':profile.registration_number,'vat':profile.vat_number,
            'email':profile.email,'phone':profile.phone,'address':profile.address,'banking':profile.banking,
            'logo':'/billing/business/logo/' if profile.logo else '',
            **{field:getattr(profile,field) for field in ['owner_name','bank_name','account_name','account_number','branch_code']}},
        'settings':{'prefix':seq.prefix,'next':seq.next_number,'currency':profile.default_currency,
                    'vat':profile.default_tax_rate,'terms':profile.payment_terms},
        'summary':report_data(invoices,payments,profile.default_currency),'canManage':can_manage_tool(request.user,'billing')}


@login_required
def workspace(request):
    if not can_access_app(request.user,'billing'):raise PermissionDenied
    return render(request,'billing/workspace.html',{'initial_state':state_data(request),'can_manage':can_manage_tool(request.user,'billing')})


@api(['GET'])
def state(request,data):return JsonResponse(state_data(request))


@api(['GET','POST'])
def customers(request,data):
    if request.method=='GET':
        query=request.GET.get('q','')
        clients=Client.objects.filter(Q(name__icontains=query)|Q(billing_details__name__icontains=query)|Q(billing_details__email__icontains=query)).distinct()
        return JsonResponse({'customers':[customer_data(customer_details(c)) for c in clients]})
    with transaction.atomic():
        form=checked(CustomerForm(data))
        c=form.save(commit=False)
        c.client=Client.objects.create(name=c.company_name or c.name,lead_owner=request.user,notes=c.notes)
        c.save()
    return JsonResponse(customer_data(c),status=201)


@api(['GET','POST','DELETE'])
def customer(request,data,pk):
    client=get_object_or_404(Client,pk=pk)
    c=customer_details(client)
    if request.method=='DELETE':
        client.delete();return JsonResponse({'ok':True})
    if request.method=='POST':
        with transaction.atomic():
            c=checked(CustomerForm(data,instance=c)).save()
            client.name=c.company_name or c.name;client.notes=c.notes;client.save(update_fields=['name','notes','updated_at'])
    return JsonResponse({**customer_data(c),'invoices':[invoice_data(i) for i in client.invoices.prefetch_related('lines')]})


def filtered(request):
    f=checked(DateFilterForm(request.GET)).cleaned_data
    invoices=Invoice.objects.select_related('client').prefetch_related('lines').order_by('pk')
    payments=Payment.objects.select_related('invoice__client').order_by('pk')
    for key,lookup in [('start','gte'),('end','lte')]:
        if f[key]:
            invoices=invoices.filter(**{f'issue_date__{lookup}':f[key]})
            payments=payments.filter(**{f'paid_on__{lookup}':f[key]})
    if f['q']:
        q=f['q'];invoices=invoices.filter(Q(number__icontains=q)|Q(client__name__icontains=q))
        payments=payments.filter(Q(invoice__number__icontains=q)|Q(invoice__client__name__icontains=q))
    if f['method']:payments=payments.filter(payment_method=f['method'])
    return [i for i in invoices if not f['status'] or invoice_status(i)==f['status']],list(payments)


@api(['GET','POST'])
def invoices(request,data):
    if request.method=='GET':return JsonResponse({'invoices':[invoice_data(i) for i in filtered(request)[0]]})
    return JsonResponse(invoice_data(save_workspace_invoice(request.company,request.user,data)),status=201)


@api(['GET','POST','DELETE'])
def invoice(request,data,pk):
    i=get_object_or_404(Invoice,pk=pk)
    if request.method=='DELETE':
        if i.status!=Invoice.Status.DRAFT or i.payments.exists():raise ValidationError('Only unpaid draft invoices can be deleted. Cancel issued invoices to retain accounting history.')
        i.delete();return JsonResponse({'ok':True})
    if request.method=='POST':i=save_workspace_invoice(request.company,request.user,data,pk)
    return JsonResponse(invoice_data(i))


@api(['POST'])
def invoice_action(request,data,pk,action):
    with transaction.atomic():
        Company.objects.select_for_update().get(pk=request.company.pk)
        i=get_object_or_404(Invoice.objects.select_for_update(),pk=pk)
        if action=='duplicate':
            payload={'customer':i.client_id,'issue_date':timezone.localdate(),'due_date':max(i.due_date,timezone.localdate()),
                'status':'Draft','tax_rate':i.lines.first().tax_rate if i.lines.exists() else 0,'discount':i.discount,
                'banking':i.banking,'notes':i.notes,'terms':i.terms,
                'items':list(i.lines.values('description','quantity','unit_price'))}
            i=save_workspace_invoice(request.company,request.user,payload)
        elif action=='cancel':i=cancel_invoice(i,request.user)
        elif action=='sent':
            from functionalities.billing.services import issue_invoice
            i=issue_invoice(invoice=i)
        elif action=='paid':
            workspace_payment(request.company,request.user,{'invoice':pk,'amount':i.balance_due,
                'payment_date':timezone.localdate(),'payment_method':'Other'})
            i.refresh_from_db()
        else:raise Http404
    return JsonResponse(invoice_data(i))


@api(['GET','POST'])
def payments(request,data):
    if request.method=='GET':return JsonResponse({'payments':[payment_data(p) for p in filtered(request)[1]]})
    get_object_or_404(Invoice,pk=data.get('invoice'))
    return JsonResponse(payment_data(workspace_payment(request.company,request.user,data)),status=201)


@api(['GET'])
def reports(request,data):return JsonResponse(report_data(*filtered(request),currency=profile_for(request.company).default_currency))


@api(['POST'])
def email_invoice(request,data,pk):
    get_object_or_404(Invoice,pk=pk)
    from .invoice_email import queue_invoice_email
    notification=queue_invoice_email(user=request.user,invoice_id=pk,recipient=data.get('recipient'),request_id=data.get('request_id'))
    notification.refresh_from_db()
    return JsonResponse({'id':notification.pk,'status':notification.status,
        'detail':{'sent':'SMTP accepted the invoice email with its PDF attachment. Inbox delivery is not yet confirmed.',
                  'failed':'Email delivery failed. The PDF is retained in the outbox for retry; no new invoice is needed.',
                  'pending':'Invoice email queued for delivery.'}.get(notification.status,'Invoice email is being processed.')},
        status=202 if notification.status in ('sent','pending','processing') else 503)


@api(['POST'])
def profile(request,data):
    checked(ProfileForm(request.POST,request.FILES,instance=profile_for(request.company))).save()
    return JsonResponse({'ok':True})


@api(['POST'])
def settings(request,data):
    clean=checked(SettingsForm(data)).cleaned_data
    with transaction.atomic():
        Company.objects.select_for_update().get(pk=request.company.pk)
        p=profile_for(request.company)
        if Invoice.objects.exclude(currency=clean['default_currency']).exists():raise ValidationError('Currency cannot change while invoices in another currency exist.')
        seq,_=NumberSequence.objects.select_for_update().get_or_create(key='invoice',defaults={'prefix':'INV'})
        if clean['next_invoice_number']<seq.next_number:raise ValidationError('The next invoice number cannot move backwards.')
        seq.prefix=clean['invoice_prefix'];seq.next_number=clean['next_invoice_number'];seq.save()
        for key in ['default_currency','default_tax_rate','payment_terms']:setattr(p,key,clean[key])
        p.save()
    return JsonResponse({'ok':True})


@login_required
def logo(request):
    p=profile_for(request.company)
    if not p.logo:raise Http404
    return FileResponse(p.logo.open('rb'))


@login_required
def print_invoice(request,pk):
    i=get_object_or_404(Invoice.objects.select_related('client').prefetch_related('lines'),pk=pk)
    customer=customer_details(i.client);customer.company_name=i.client.name
    return render(request,'billing/workspace_print.html',{'invoice':i,'business':profile_for(request.company),
        'customer':customer,'invoice_status':invoice_status(i),'tax_rate':i.lines.first().tax_rate if i.lines.exists() else 0})
