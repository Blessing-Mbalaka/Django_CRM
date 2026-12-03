"""Atomic, tenant-scoped stock actions shared by QR and manual item codes."""
import hashlib
import json
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounts.access_policy import can_manage_tool
from apps.accounting.models import Account, JournalEntry
from apps.companies.models import Company
from apps.companies.tenancy import company_context
from apps.inventory.models import InventoryScanOperation, StockLocation
from apps.products.models import Product
from apps.sales.models import SalesOrder, SalesOrderLine
from functionalities.accounting.posting import post_source, system_accounts
from functionalities.clients.services import apply_visibility_filter
from apps.clients.models import Client
from functionalities.inventory.services import record_movement, weighted_average_cost
from functionalities.sales.services import confirm_sales_order, fulfil_sales_order, invoice_sales_order


def confirm_scan(*, user, product, data):
    if not user.is_active or not user.has_verified_access or product.company_id != user.company_id:
        raise PermissionDenied
    if not can_manage_tool(user, 'inventory'):
        raise PermissionDenied('Inventory Manage access is required.')
    action = data['action']
    if action not in ('sale', 'internal_use', 'damage', 'transfer'):
        raise ValidationError('Choose a valid stock action.')
    if action == 'sale' and not can_manage_tool(user, 'sales'):
        raise PermissionDenied('Sales Manage access is required.')
    if data.get('create_invoice') and not can_manage_tool(user, 'billing'):
        raise PermissionDenied('Invoicing Manage access is required.')
    payload = {key: str(getattr(value, 'pk', value)) for key, value in data.items() if key != 'request_key'}
    payload['product'] = str(product.pk)
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    # A stable company row also serialises first-use sales/invoice sequences.
    # Product locks coordinate with all other stock movement entry points.
    with company_context(user.company_id), transaction.atomic():
        company = Company.objects.select_for_update().get(pk=user.company_id)
        if not company.is_active:
            raise PermissionDenied
        existing = InventoryScanOperation.objects.filter(actor=user, request_key=data['request_key']).first()
        if existing:
            if existing.input_digest != digest:
                raise ValidationError('This confirmation was already used for different details. Open the item again to start another action.')
            return existing
        product = Product.objects.select_for_update().get(pk=product.pk, is_active=True, product_type=Product.Type.STOCK)
        location = StockLocation.objects.get(pk=data['location'].pk, is_active=True)
        quantity = data['quantity']
        if not quantity.is_finite() or quantity <= 0 or quantity.as_tuple().exponent < -3:
            raise ValidationError('Enter a positive quantity with at most three decimal places.')
        operation = InventoryScanOperation.objects.create(product=product, actor=user, request_key=data['request_key'], input_digest=digest, action=action)
        today = timezone.localdate()
        result = {'action': action, 'product': product.name, 'item_code': product.item_code, 'quantity': str(quantity), 'location': location.name, 'reference': f'SCAN-{operation.pk}', 'invoice': '', 'accounting': '', 'warning': ''}
        if action == 'sale':
            customer = apply_visibility_filter(Client.objects.all(), user).get(pk=data['customer'].pk)
            price = data['unit_price']
            if not price.is_finite() or price < 0:
                raise ValidationError('Enter a valid price.')
            if quantity * price * (1 + product.tax_rate / 100) > Decimal('999999999999.99'):
                raise ValidationError('This sale exceeds the supported transaction total. Reduce the quantity or price.')
            order = SalesOrder.objects.create(client=customer, location=location, order_date=today, created_by=user, notes=data.get('note', ''))
            SalesOrderLine.objects.create(sales_order=order, product=product, description=product.name, quantity=quantity, unit_price=price, tax_rate=product.tax_rate)
            order = confirm_sales_order(sales_order=order)
            fulfilment = fulfil_sales_order(sales_order=order, fulfilled_on=today, user=user, reference=result['reference'])
            result.update(reference=order.number, order_id=order.pk, customer=customer.name, total=str(order.total))
            if data.get('create_invoice'):
                due = data.get('due_date')
                if not due or due < today:
                    raise ValidationError('Choose today or a later invoice due date.')
                invoice = invoice_sales_order(sales_order=order, due_date=due, user=user)
                result.update(invoice=invoice.number, invoice_id=invoice.pk)
            journals = JournalEntry.objects.filter(source_type='fulfilment', source_id=fulfilment.pk).count()
            if result.get('invoice_id'):
                journals += JournalEntry.objects.filter(source_type='invoice', source_id=result['invoice_id']).count()
            result['accounting'] = f'{journals} journal entries posted.' if journals else 'No journal entries posted (no configured accounts or zero value).'
            if not result['invoice']:
                result['warning'] = 'Sale and stock issue recorded. Create the invoice in Sales when ready; revenue has not been invoiced. No payment was recorded.'
            else:
                result['warning'] = 'Invoice issued. No payment was recorded; record payment through Invoicing when received.'
        else:
            cost = weighted_average_cost(product=product, location=location)
            movement = record_movement(product=product, location=location, movement_type='issue' if action == 'transfer' else 'adjustment_out', quantity=quantity, unit_cost=cost, occurred_on=today, user=user, reference=result['reference'], source_type='inventory_scan', source_id=operation.pk)
            if action == 'transfer':
                destination = StockLocation.objects.get(pk=data['destination'].pk, is_active=True)
                if destination == location:
                    raise ValidationError('Choose a different destination location.')
                record_movement(product=product, location=destination, movement_type='receipt', quantity=quantity, unit_cost=movement.unit_cost, occurred_on=today, user=user, reference=result['reference'], source_type='inventory_scan', source_id=operation.pk)
                result.update(destination=destination.name, accounting='Stock value transferred between locations; no expense or revenue recorded.')
            else:
                if not data.get('note', '').strip():
                    raise ValidationError('A reason is required for this removal.')
                value = (quantity * movement.unit_cost).quantize(Decimal('.01'))
                accounts = system_accounts(Account.SystemRole.GENERAL_EXPENSE, Account.SystemRole.INVENTORY) if value else None
                if accounts:
                    post_source(source_type='inventory_scan', source_id=operation.pk, date=today, reference=result['reference'], description=f'{action.replace("_", " ").title()}: {product.name} — {data["note"]}'[:255], lines=[{'account': accounts[Account.SystemRole.GENERAL_EXPENSE], 'debit': value}, {'account': accounts[Account.SystemRole.INVENTORY], 'credit': value}], user=user)
                    result['accounting'] = 'Expense and inventory journal posted.'
                else:
                    result['accounting'] = 'Stock removal recorded. No journal posted (no configured accounts or zero value).'
            result['note'] = data.get('note', '')
        operation.result = result
        operation.save(update_fields=['result'])
        return operation
