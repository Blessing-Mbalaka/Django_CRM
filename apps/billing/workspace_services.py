from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from apps.companies.models import Company
from functionalities.billing.services import issue_invoice,record_payment
from .models import Invoice,InvoiceLine,NumberSequence,InvoicingProfile
from .workspace_forms import InvoiceForm,ItemForm,PaymentForm


def checked(form):
    if not form.is_valid():raise ValidationError({key:list(value) for key,value in form.errors.items()})
    return form


def profile_for(company):
    first=Invoice.objects.order_by('pk').first()
    return InvoicingProfile.objects.get_or_create(company=company,defaults={'business_name':company.name,
        'email':company.email,'default_currency':first.currency if first else 'ZAR'})[0]


def next_number():
    seq,_=NumberSequence.objects.get_or_create(key='invoice',defaults={'prefix':'INV'})
    NumberSequence.objects.filter(pk=seq.pk).update(next_number=F('next_number'))
    seq=NumberSequence.objects.select_for_update().get(pk=seq.pk)
    while True:
        number=f'{seq.prefix}-{seq.next_number:06d}'
        seq.next_number+=1
        if not Invoice.objects.filter(number=number).exists():break
    seq.save(update_fields=['next_number'])
    return number


@transaction.atomic
def save_workspace_invoice(company,user,data,invoice_id=None):
    Company.objects.select_for_update().get(pk=company.pk)
    clean=checked(InvoiceForm(data)).cleaned_data
    raw=data.get('items')
    if not isinstance(raw,list) or not 1 <= len(raw) <=100:
        raise ValidationError('An invoice needs between 1 and 100 line items.')
    rows=[]
    for index,item in enumerate(raw):
        if not isinstance(item,dict):raise ValidationError('Each item must be an object.')
        row=checked(ItemForm(item)).cleaned_data
        rows.append(InvoiceLine(**row,tax_rate=clean['tax_rate'],position=index))
    subtotal=sum((row.net_amount for row in rows),Decimal('0'))
    tax=sum((row.tax_amount for row in rows),Decimal('0'))
    if subtotal+tax > Decimal('999999999999.99') or clean['discount'] > subtotal+tax:
        raise ValidationError('Check the amounts: discount cannot exceed total and amounts must be within supported limits.')
    invoice=Invoice.objects.select_for_update().get(pk=invoice_id) if invoice_id else Invoice(created_by=user)
    if invoice.pk and invoice.status!=Invoice.Status.DRAFT:
        raise ValidationError('Issued invoices are immutable. Duplicate the invoice to prepare a revised draft, or cancel an unpaid invoice.')
    invoice.client=clean['customer']
    for name in ['issue_date','due_date','discount','banking','notes','terms']:setattr(invoice,name,clean[name])
    if not invoice.pk:
        invoice.currency=profile_for(company).default_currency
        invoice.number=next_number()
    invoice.save()
    invoice.lines.all().delete()
    for row in rows:row.invoice=invoice
    InvoiceLine.objects.bulk_create(rows)
    if clean['status']=='Unpaid':invoice=issue_invoice(invoice=invoice)
    elif clean['status']=='Cancelled':invoice.status=Invoice.Status.VOID;invoice.save(update_fields=['status','updated_at'])
    return invoice


@transaction.atomic
def workspace_payment(company,user,data):
    Company.objects.select_for_update().get(pk=company.pk)
    clean=checked(PaymentForm(data)).cleaned_data
    invoice=Invoice.objects.select_for_update().get(pk=clean.pop('invoice'))
    if clean['payment_date']<invoice.issue_date:raise ValidationError('Payment date cannot precede the invoice issue date.')
    payment=record_payment(invoice=invoice,amount=clean['amount'],paid_on=clean['payment_date'],user=user,reference=clean['reference'])
    payment.payment_method=clean['payment_method'];payment.notes=clean['notes']
    payment.save(update_fields=['payment_method','notes'])
    return payment


@transaction.atomic
def cancel_invoice(invoice,user):
    invoice=Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.payments.exists():raise ValidationError('Invoices with payments cannot be cancelled.')
    if invoice.status==Invoice.Status.VOID:return invoice
    from apps.accounting.models import JournalEntry
    from functionalities.accounting.services import reverse_entry
    entry=JournalEntry.objects.filter(source_type='invoice',source_id=invoice.pk,status=JournalEntry.Status.POSTED).first()
    if entry:reverse_entry(entry=entry,reversal_date=timezone.localdate(),user=user,description=f'Cancellation of {invoice.number}')
    invoice.status=Invoice.Status.VOID;invoice.save(update_fields=['status','updated_at'])
    return invoice
