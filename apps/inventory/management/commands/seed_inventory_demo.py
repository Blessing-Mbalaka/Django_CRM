"""A dedicated synthetic company for phone scanning, never a production seed."""
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User, UserToolAccess
from apps.accounting.models import Account, JournalEntry
from apps.clients.models import Client
from apps.companies.models import Company
from apps.companies.tenancy import company_context
from apps.inventory.models import InventorySettings, StockLocation, StockMovement
from apps.products.models import Product
from functionalities.accounting.posting import post_source
from functionalities.inventory.services import record_movement, stock_on_hand

PASSWORD = 'Inventory-Wifi-482!'


class Command(BaseCommand):
    help = 'Create an idempotent inventory Wi-Fi demo company with synthetic logins and opening stock (development only).'

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError('This synthetic seed is available only in development settings.')
        company, _ = Company.objects.get_or_create(slug='inventory-wifi-demo', defaults={'name': 'Companion Retail Demo', 'industry': 'Retail'})
        company = Company.objects.select_for_update().get(pk=company.pk)
        if company.name != 'Companion Retail Demo' or company.is_original:
            raise CommandError('The demo company code is already in use. No data was changed.')
        with company_context(company):
            users = {}
            for key, role, name in [('owner', 'admin', 'Demo Owner'), ('operator', 'staff', 'Stock Operator'), ('viewer', 'staff', 'Stock Viewer')]:
                email = f'{key}@inventory-demo.example.test'
                user, created = User.all_companies.get_or_create(company=company, username=f'inventory-demo-{key}', defaults={'email': email, 'first_name': name, 'role': role, 'verified_email': email, 'email_verified_at': timezone.now()})
                if created:
                    user.set_password(PASSWORD)
                    user.save(update_fields=['password'])
                users[key] = user
                for tool, level in ({'inventory': 'manage', 'sales': 'manage', 'billing': 'manage', 'clients': 'view'} if key == 'operator' else {'inventory': 'view', 'sales': 'none', 'billing': 'none'} if key == 'viewer' else {}).items():
                    UserToolAccess.objects.get_or_create(user=user, tool=tool, defaults={'level': level, 'granted_by': users['owner']})
                self.stdout.write(f'{key.title()}: {email} | username: {user.username} | {"initial password: " + PASSWORD if created else "existing password retained"}')
            InventorySettings.objects.get_or_create(defaults={'business_name': company.name, 'currency': 'ZAR'})
            shop, _ = StockLocation.objects.get_or_create(code='SHOP', defaults={'name': 'Shop floor'})
            store, _ = StockLocation.objects.get_or_create(code='STORE', defaults={'name': 'Storeroom'})
            for name in ('Walk-in customer', 'Ubuntu Office Supplies'):
                Client.objects.get_or_create(name=name, defaults={'visibility': 'shared'})
            chart = {}
            for code, name, kind, role in [
                ('1000', 'Inventory', 'asset', 'inventory'), ('1100', 'Customer receivables', 'asset', 'accounts_receivable'),
                ('1200', 'Demo bank', 'asset', 'bank'), ('2100', 'Output VAT', 'liability', 'output_vat'),
                ('3000', 'Opening equity', 'equity', None), ('4000', 'Sales revenue', 'revenue', 'sales_revenue'),
                ('5000', 'Cost of goods sold', 'expense', 'cost_of_goods_sold'), ('5100', 'Stock use and damage', 'expense', 'general_expense'),
            ]:
                chart[code], _ = Account.objects.get_or_create(code=code, defaults={'name': name, 'account_type': kind, 'system_role': role})
            added_value = Decimal('0')
            for sku, name, price, cost, shop_qty, store_qty in [
                ('DEMO-BAG', 'Everyday canvas bag', '120', '60', '20', '10'),
                ('DEMO-NOTE', 'A5 business notebook', '45', '18', '30', '20'),
                ('DEMO-COFFEE', 'Coffee beans 250g', '90', '42', '12', '8'),
            ]:
                product, _ = Product.objects.get_or_create(sku=sku, defaults={'name': name, 'sales_price': price, 'cost_price': cost, 'tax_rate': '15'})
                for location, quantity in [(shop, shop_qty), (store, store_qty)]:
                    if not StockMovement.objects.filter(product=product, location=location, source_type='inventory_demo_opening').exists():
                        movement = record_movement(product=product, location=location, movement_type='receipt', quantity=quantity, unit_cost=cost, occurred_on=timezone.localdate(), user=users['owner'], reference='Wi-Fi demo opening stock', source_type='inventory_demo_opening', source_id=product.pk)
                        added_value += movement.quantity * Decimal(str(movement.unit_cost))
                self.stdout.write(f'{product.name} | SKU {sku} | code {product.item_code} | shop {stock_on_hand(product=product, location=shop)} | store {stock_on_hand(product=product, location=store)}')
            if added_value:
                # Post each seed addition separately; retries never reset sold stock.
                source_id = StockMovement.objects.filter(source_type='inventory_demo_opening').order_by('-pk').values_list('pk', flat=True).first()
                if not JournalEntry.objects.filter(source_type='inventory_demo_opening', source_id=source_id).exists():
                    post_source(source_type='inventory_demo_opening', source_id=source_id, date=timezone.localdate(), reference='DEMO-OPENING', description='Synthetic opening inventory', lines=[{'account': chart['1000'], 'debit': added_value}, {'account': chart['3000'], 'credit': added_value}], user=users['owner'])
            self.stdout.write(self.style.SUCCESS('Companion Retail Demo is ready. Existing demo passwords and stock activity were preserved.'))
