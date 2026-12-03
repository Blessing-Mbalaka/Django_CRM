import uuid
from decimal import Decimal

from django import forms
from django.utils import timezone

from apps.accounts.access_policy import can_manage_tool
from apps.clients.models import Client
from functionalities.clients.services import apply_visibility_filter
from .models import StockLocation


class ScanActionForm(forms.Form):
    request_key = forms.UUIDField(widget=forms.HiddenInput)
    action = forms.ChoiceField(label='What would you like to do?')
    location = forms.ModelChoiceField(queryset=StockLocation.objects.none(), label='From location')
    quantity = forms.DecimalField(max_digits=14, decimal_places=3, min_value=Decimal('0.001'), initial=1)
    customer = forms.ModelChoiceField(queryset=Client.objects.none(), required=False)
    unit_price = forms.DecimalField(max_digits=14, decimal_places=2, min_value=0, required=False, label='Unit price (before tax)')
    create_invoice = forms.BooleanField(required=False, label='Issue an invoice')
    due_date = forms.DateField(required=False, widget=forms.DateInput(attrs={'type': 'date'}), label='Invoice due date')
    destination = forms.ModelChoiceField(queryset=StockLocation.objects.none(), required=False, label='To location')
    note = forms.CharField(max_length=500, required=False, widget=forms.Textarea(attrs={'rows': 2}), label='Note / reason')

    def __init__(self, *args, user, product, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        sale = can_manage_tool(user, 'sales')
        invoice = sale and can_manage_tool(user, 'billing')
        actions = [('sale', 'Record a sale')] if sale else []
        self.fields['action'].choices = actions + [('internal_use', 'Internal use'), ('damage', 'Damaged stock'), ('transfer', 'Transfer stock')]
        locations = StockLocation.objects.filter(company_id=user.company_id, is_active=True)
        self.fields['location'].queryset = locations
        self.fields['destination'].queryset = locations
        if sale:
            self.fields['customer'].queryset = apply_visibility_filter(Client.objects.filter(company_id=user.company_id), user)
        else:
            self.fields['customer'].disabled = self.fields['unit_price'].disabled = True
        if not invoice:
            self.fields['create_invoice'].disabled = self.fields['due_date'].disabled = True
        self.initial.update(request_key=uuid.uuid4(), unit_price=product.sales_price, due_date=timezone.localdate())
        if locations.count() == 1:
            self.initial['location'] = locations.first().pk
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'scan-input')

    def clean(self):
        data = super().clean()
        if self.data.get('create_invoice') and not can_manage_tool(self.user, 'billing'):
            self.add_error(None, 'Invoicing Manage access is required to issue an invoice.')
        action = data.get('action')
        if action == 'sale':
            if not data.get('customer'):
                self.add_error('customer', 'Select a customer for this sale.')
            if data.get('unit_price') is None:
                self.add_error('unit_price', 'Enter the sale price.')
            if data.get('create_invoice'):
                if not data.get('due_date') or data['due_date'] < timezone.localdate():
                    self.add_error('due_date', 'Choose today or a later due date.')
            data['destination'] = None
        else:
            data.update(customer=None, unit_price=None, create_invoice=False, due_date=None)
            if action != 'transfer':
                data['destination'] = None
        if action == 'transfer':
            if not data.get('destination') or data['destination'] == data.get('location'):
                self.add_error('destination', 'Choose a different destination location.')
        if action in ('internal_use', 'damage') and not data.get('note', '').strip():
            self.add_error('note', 'Add a short reason for the stock removal.')
        return data
