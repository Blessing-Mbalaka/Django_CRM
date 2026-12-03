from uuid import uuid4
from decimal import Decimal
from django import forms
from django.utils import timezone
from apps.clients.models import Client
from .models import BillingCustomer, InvoicingProfile


class CustomerForm(forms.ModelForm):
    class Meta:
        model = BillingCustomer
        fields = ['name','company_name','email','phone','address','vat_number','notes']


class ProfileForm(forms.ModelForm):
    class Meta:
        model = InvoicingProfile
        exclude = ['company','default_currency','default_tax_rate','payment_terms']

    def clean_logo(self):
        logo=self.cleaned_data.get('logo')
        if logo and hasattr(logo,'content_type'):
            if logo.size > 2*1024*1024 or logo.image.format not in ('PNG','JPEG','WEBP'):
                raise forms.ValidationError('Use a PNG, JPEG or WebP logo smaller than 2 MB.')
            logo.name=uuid4().hex+'.'+{'PNG':'png','JPEG':'jpg','WEBP':'webp'}[logo.image.format]
        return logo


class InvoiceForm(forms.Form):
    customer=forms.ModelChoiceField(queryset=Client.objects.none())
    issue_date=forms.DateField()
    due_date=forms.DateField()
    status=forms.ChoiceField(choices=[(x,x) for x in ['Draft','Unpaid','Cancelled']])
    tax_rate=forms.DecimalField(max_digits=5,decimal_places=2,min_value=0,max_value=100)
    discount=forms.DecimalField(max_digits=14,decimal_places=2,min_value=0)
    banking=forms.CharField(required=False)
    notes=forms.CharField(required=False)
    terms=forms.CharField(required=False)

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['customer'].queryset=Client.objects.all()

    def clean(self):
        data=super().clean()
        if data.get('issue_date') and data.get('due_date') and data['due_date'] < data['issue_date']:
            self.add_error('due_date','Due date cannot precede the issue date.')
        return data


class ItemForm(forms.Form):
    description=forms.CharField(max_length=255)
    quantity=forms.DecimalField(max_digits=12,decimal_places=2,min_value=Decimal('.01'))
    unit_price=forms.DecimalField(max_digits=14,decimal_places=2,min_value=0)


class PaymentForm(forms.Form):
    invoice=forms.IntegerField(min_value=1)
    amount=forms.DecimalField(max_digits=14,decimal_places=2,min_value=Decimal('.01'))
    payment_date=forms.DateField()
    payment_method=forms.ChoiceField(choices=[(x,x) for x in ['EFT','Bank Transfer','EFT / Bank Transfer','Cash','Card','Other']])
    reference=forms.CharField(max_length=120,required=False)
    notes=forms.CharField(required=False)

    def clean_payment_date(self):
        value=self.cleaned_data['payment_date']
        if value > timezone.localdate():raise forms.ValidationError('Payments cannot be recorded in the future.')
        return value


class SettingsForm(forms.Form):
    default_currency=forms.ChoiceField(choices=[('ZAR','ZAR'),('USD','USD')])
    default_tax_rate=forms.DecimalField(max_digits=5,decimal_places=2,min_value=0,max_value=100)
    payment_terms=forms.CharField(required=False)
    invoice_prefix=forms.RegexField(regex=r'^[A-Za-z0-9_-]{1,20}$',max_length=20)
    next_invoice_number=forms.IntegerField(min_value=1,max_value=999999999)


class DateFilterForm(forms.Form):
    start=forms.DateField(required=False)
    end=forms.DateField(required=False)
    q=forms.CharField(required=False,max_length=200)
    status=forms.ChoiceField(required=False,choices=[('', 'All')]+[(x,x) for x in ['Draft','Unpaid','Paid','Overdue','Cancelled']])
    method=forms.CharField(required=False,max_length=30)

    def clean(self):
        data=super().clean()
        if data.get('start') and data.get('end') and data['start']>data['end']:
            raise forms.ValidationError('Start date must be before end date.')
        return data
