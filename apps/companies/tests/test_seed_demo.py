from apps.accounts.test_helpers import mark_fixture_verified
from io import StringIO

from django.core.management import call_command
from django.test import TestCase, override_settings

from apps.accounts.models import User
from apps.billing.models import Invoice
from apps.clients.models import Client
from apps.inventory.models import StockMovement
from apps.marketing.models import MarketingContact
from apps.products.models import Product
from apps.purchasing.models import PurchaseOrder, Supplier, SupplierBill
from apps.sales.models import SalesOrder


@override_settings(DEBUG=True)
class SeedDemoCommandTests(TestCase):
    def run_seed(self):
        output = StringIO()
        call_command("seed_demo", stdout=output)
        return output.getvalue()

    def test_seed_is_idempotent_and_commercial_records_align(self):
        self.run_seed()
        first_counts = self._counts()

        output = self.run_seed()

        self.assertIn("Demo data ready", output)
        self.assertEqual(self._counts(), first_counts)
        order = PurchaseOrder.objects.get(number="DEMO-PO-0001")
        self.assertEqual(order.status, PurchaseOrder.Status.RECEIVED)
        self.assertTrue(all(line.quantity == line.received_quantity for line in order.lines.all()))
        bill = SupplierBill.objects.get(purchase_order=order)
        self.assertEqual(bill.total, bill.subtotal + bill.tax_total)
        self.assertEqual(bill.balance_due, bill.total - bill.amount_paid)
        sale = SalesOrder.objects.get(number="DEMO-SO-0001")
        invoice = Invoice.objects.get(number="DEMO-INV-0001")
        self.assertEqual(sale.invoice, invoice)
        self.assertEqual(sale.total, invoice.total)
        self.assertEqual(Product.objects.filter(sku__startswith="DEMO-").count(), 30)
        self.assertEqual(Supplier.objects.filter(tax_number__startswith="DEMO-").count(), 8)
        self.assertTrue(
            StockMovement.objects.filter(reference="DEMO-GR-0001-DEMO-PPE-HAT", movement_type="receipt").exists()
        )

    def test_seeded_customer_page_shows_linked_contacts(self):
        self.run_seed()
        user = mark_fixture_verified(User.objects.get(username="demo.ceo"))
        client_record = Client.objects.get(name="Demo · Mzansi Fresh Foods")
        self.client.force_login(user)

        response = self.client.get(f"/clients/{client_record.pk}/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Lebo Maseko")
        self.assertContains(response, "lebo.maseko@example.test")

    def _counts(self):
        return {
            "users": User.objects.filter(username__startswith="demo.").count(),
            "suppliers": Supplier.objects.filter(tax_number__startswith="DEMO-").count(),
            "clients": Client.objects.filter(name__startswith="Demo ·").count(),
            "contacts": MarketingContact.objects.filter(source="SME CRM demo").count(),
            "products": Product.objects.filter(sku__startswith="DEMO-").count(),
            "purchase_orders": PurchaseOrder.objects.filter(number__startswith="DEMO-").count(),
            "sales_orders": SalesOrder.objects.filter(number__startswith="DEMO-").count(),
            "invoices": Invoice.objects.filter(number__startswith="DEMO-").count(),
        }
