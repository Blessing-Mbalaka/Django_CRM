import uuid
from decimal import Decimal

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User, UserToolAccess
from apps.accounts.test_helpers import verified_user
from apps.accounting.models import Account, JournalEntry
from apps.billing.models import Invoice
from apps.clients.models import Client
from apps.companies.models import Company
from apps.companies.tenancy import company_context
from apps.products.models import Product
from apps.sales.models import SalesOrder
from functionalities.inventory.services import record_movement, stock_on_hand, inventory_value
from .models import InventoryScanOperation, StockLocation, StockMovement


@override_settings(PUBLIC_APP_URL='http://testserver')
class InventoryScanningTests(TestCase):
    def setUp(self):
        self.user = verified_user(User.objects, username='scan-owner', password='test-pass-123', role='admin')
        self.company = self.user.company
        self.product = Product.objects.create(sku='SCAN-1', name='Canvas bag', sales_price='100', cost_price='20')
        self.location = StockLocation.objects.create(code='SHOP', name='Shop')
        self.other_location = StockLocation.objects.create(code='STORE', name='Storeroom')
        self.customer = Client.objects.create(name='Customer')
        record_movement(product=self.product, location=self.location, movement_type='receipt', quantity='5', unit_cost='20', occurred_on=timezone.localdate(), user=self.user)
        self.client.force_login(self.user)
        self.url = reverse('inventory:scan_item', kwargs={'scan_id': self.product.scan_id})

    def payload(self, **changes):
        data = dict(request_key=str(uuid.uuid4()), action='sale', location=self.location.pk, quantity='2', customer=self.customer.pk, unit_price='100', due_date=timezone.localdate().isoformat(), create_invoice='on', note='Counter sale')
        data.update(changes)
        return data

    def stock(self, location=None):
        return stock_on_hand(product=self.product, location=location or self.location)

    def chart(self):
        for index, (role, kind) in enumerate([
            ('inventory', 'asset'), ('cost_of_goods_sold', 'expense'), ('general_expense', 'expense'),
            ('accounts_receivable', 'asset'), ('sales_revenue', 'revenue'), ('output_vat', 'liability'),
        ]):
            Account.objects.create(code=str(1000 + index), name=role, account_type=kind, system_role=role)

    def test_label_and_fallback_lookup_are_company_scoped_and_never_move_stock(self):
        for url in [self.url, reverse('inventory:item_label', args=[self.product.scan_id])]:
            response = self.client.get(url)
            self.assertContains(response, self.product.item_code)
        for code in (self.product.item_code.lower(), self.product.sku, f'http://testserver{self.url}', str(self.product.scan_id)):
            self.assertRedirects(self.client.get(reverse('inventory:scan_lookup'), {'code': code}), self.url, fetch_redirect_response=False)
        self.assertEqual(self.stock(), Decimal('5'))
        self.assertFalse(InventoryScanOperation.objects.exists())
        self.assertFalse(SalesOrder.objects.exists())
        response = self.client.get(reverse('inventory:item_qr', args=[self.product.scan_id]))
        self.assertEqual(response['Content-Type'], 'image/png')
        self.assertTrue(response.content.startswith(b'\x89PNG'))

    def test_label_login_preserves_scanned_destination(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('next=', response.url)
        self.assertIn(self.url, response.url)
        self.assertNotIn(self.product.name, response.content.decode())

    def test_invoiced_sale_and_retry_post_accounting_once(self):
        self.chart()
        data = self.payload()
        first = self.client.post(self.url, data)
        second = self.client.post(self.url, data)
        self.assertEqual(first.status_code, 302)
        self.assertEqual(first.url, second.url)
        self.assertEqual(self.stock(), Decimal('3'))
        self.assertEqual(SalesOrder.objects.count(), 1)
        self.assertEqual(Invoice.objects.count(), 1)
        self.assertEqual(InventoryScanOperation.objects.count(), 1)
        self.assertEqual(JournalEntry.objects.filter(status='posted').count(), 2)
        self.assertEqual(Invoice.objects.get().total, Decimal('230'))
        self.assertEqual(SalesOrder.objects.get().status, 'fulfilled')
        for entry in JournalEntry.objects.all():
            self.assertEqual(entry.total_debit, entry.total_credit)
        self.assertContains(self.client.get(first.url), 'No payment was recorded')

    def test_same_confirmation_cannot_be_reused_for_different_input(self):
        data = self.payload(create_invoice='')
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        data['quantity'] = '1'
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, 'already used for different details', status_code=400)
        self.assertEqual(self.stock(), Decimal('3'))

    def test_overselling_rolls_back_order_invoice_operation_and_movement(self):
        self.chart()
        self.assertEqual(self.client.post(self.url, self.payload(quantity='6')).status_code, 400)
        self.assertEqual(self.stock(), Decimal('5'))
        self.assertEqual(StockMovement.objects.count(), 1)
        self.assertFalse(SalesOrder.objects.exists())
        self.assertFalse(Invoice.objects.exists())
        self.assertFalse(InventoryScanOperation.objects.exists())
        self.assertFalse(JournalEntry.objects.exists())

    def test_separate_confirmations_cannot_sell_remaining_stock_twice(self):
        self.assertEqual(self.client.post(self.url, self.payload(quantity='4')).status_code, 302)
        self.assertEqual(self.client.post(self.url, self.payload(quantity='2')).status_code, 400)
        self.assertEqual(self.stock(), Decimal('1'))
        self.assertEqual(SalesOrder.objects.count(), 1)

    def test_transfer_conserves_quantity_and_cost_without_revenue(self):
        self.chart()
        data = self.payload(action='transfer', destination=self.other_location.pk, create_invoice='', note='Move to store')
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.stock(), Decimal('3'))
        self.assertEqual(self.stock(self.other_location), Decimal('2'))
        self.assertEqual(inventory_value(product=self.product, location=self.location) + inventory_value(product=self.product, location=self.other_location), Decimal('100'))
        self.assertFalse(JournalEntry.objects.exists())
        self.assertFalse(SalesOrder.objects.exists())
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        self.assertEqual(StockMovement.objects.count(), 3)

    def test_damage_and_internal_use_are_expensed_without_sales_or_invoices(self):
        self.chart()
        for action in ('damage', 'internal_use'):
            self.assertEqual(self.client.post(self.url, self.payload(action=action, quantity='1', create_invoice='', note='Approved removal')).status_code, 302)
        self.assertEqual(self.stock(), Decimal('3'))
        self.assertEqual(JournalEntry.objects.filter(source_type='inventory_scan', status='posted').count(), 2)
        self.assertFalse(SalesOrder.objects.exists())
        self.assertFalse(Invoice.objects.exists())

    def test_incomplete_accounts_roll_back_removal(self):
        Account.objects.create(code='1000', name='Inventory', account_type='asset', system_role='inventory')
        response = self.client.post(self.url, self.payload(action='damage', create_invoice='', note='Broken'))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.stock(), Decimal('5'))
        self.assertFalse(InventoryScanOperation.objects.exists())

    def test_validation_rejects_invalid_quantity_price_and_transfer(self):
        for change in ({'quantity': '0'}, {'quantity': '-1'}, {'quantity': '1.0001'}, {'quantity': 'NaN'}, {'unit_price': '-1'}, {'action': 'transfer', 'destination': self.location.pk}, {'action': 'damage', 'note': ''}):
            with self.subTest(change=change):
                self.assertEqual(self.client.post(self.url, self.payload(**change)).status_code, 400)
        self.assertEqual(self.stock(), Decimal('5'))

    def test_inventory_view_access_cannot_submit(self):
        UserToolAccess.objects.create(user=self.user, tool='inventory', level='view', granted_by=self.user)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.client.post(self.url, self.payload()).status_code, 403)
        self.assertEqual(self.stock(), Decimal('5'))

    def test_inventory_access_does_not_grant_sales_or_billing(self):
        UserToolAccess.objects.create(user=self.user, tool='sales', level='none', granted_by=self.user)
        self.assertNotContains(self.client.get(self.url), 'Record a sale')
        self.assertEqual(self.client.post(self.url, self.payload()).status_code, 400)
        UserToolAccess.objects.filter(user=self.user, tool='sales').delete()
        UserToolAccess.objects.create(user=self.user, tool='billing', level='none', granted_by=self.user)
        self.assertEqual(self.client.post(self.url, self.payload()).status_code, 400)
        self.assertEqual(self.stock(), Decimal('5'))

    def test_cross_company_product_customer_and_locations_are_rejected(self):
        company = Company.objects.create(name='Another company', slug='scan-other')
        with company_context(company):
            product = Product.objects.create(sku='SCAN-1', name='Private stock')
            location = StockLocation.objects.create(code='OTHER', name='Other location')
            customer = Client.objects.create(name='Private customer')
        self.assertEqual(self.client.get(reverse('inventory:scan_item', args=[product.scan_id])).status_code, 404)
        lookup = self.client.get(reverse('inventory:scan_lookup'), {'code': product.item_code})
        self.assertContains(lookup, 'No active item matches')
        for change in ({'customer': customer.pk}, {'location': location.pk}, {'action': 'transfer', 'destination': location.pk}):
            self.assertEqual(self.client.post(self.url, self.payload(**change)).status_code, 400)
        self.assertEqual(self.stock(), Decimal('5'))

    def test_private_customers_and_other_users_receipts_remain_private(self):
        self.customer.visibility = 'private'
        self.customer.save()
        user = verified_user(User.objects, username='scan-director', role='director', password='test-pass-123')
        self.client.force_login(user)
        self.assertNotContains(self.client.get(self.url), '>Customer<')
        self.assertEqual(self.client.post(self.url, self.payload()).status_code, 400)
        self.client.force_login(self.user)
        receipt = self.client.post(self.url, self.payload()).url
        self.client.force_login(user)
        self.assertEqual(self.client.get(receipt).status_code, 404)

    def test_archived_items_have_no_active_label_or_scan(self):
        self.product.is_active = False
        self.product.save()
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.get(reverse('inventory:item_qr', args=[self.product.scan_id])).status_code, 404)
