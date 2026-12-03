"""Create a deterministic, company-scoped SME demo dataset.

The command only writes records carrying the ``DEMO`` namespace and refuses to
run against a non-debug, non-test database. Re-running it updates those records
in place instead of creating duplicates.
"""

from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from apps.accounts.demo import DEFAULT_DEMO_PASSWORD
from apps.accounts.models import User
from apps.alerts.models import Alert
from apps.billing.models import Invoice, InvoiceLine, Payment
from apps.centres.models import Centre
from apps.clients.models import Client
from apps.communication.models import CommunicationLog
from apps.companies.models import Company
from apps.companies.tenancy import company_context
from apps.engagements.models import Engagement
from apps.expenses.models import Expense, ExpenseCategory
from apps.finance.models import FinancialRecord
from apps.inventory.models import (
    InventoryCategory,
    InventorySettings,
    ProductInventoryProfile,
    ReorderRule,
    StockLocation,
    StockMovement,
)
from apps.marketing.models import MarketingContact, MarketingLead
from apps.products.models import Product
from apps.purchasing.models import (
    GoodsReceipt,
    GoodsReceiptLine,
    PurchaseOrder,
    PurchaseOrderLine,
    Supplier,
    SupplierBill,
    SupplierPayment,
)
from apps.sales.models import Fulfilment, FulfilmentLine, SalesOrder, SalesOrderLine
from apps.staff.models import StaffProfile
from apps.tasks.models import Board, BoardColumn, Task


DEMO_PREFIX = "DEMO"


class Command(BaseCommand):
    help = "Seed an idempotent, internally consistent SME CRM demo dataset."

    def add_arguments(self, parser):
        parser.add_argument(
            "--company",
            default="original",
            help="Active company code to receive the demo records (default: original).",
        )
        parser.add_argument(
            "--reset-demo-passwords",
            action="store_true",
            help="Restore the documented local password for demo users.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        self._assert_safe_database()
        try:
            company = Company.objects.get(slug=options["company"], is_active=True)
        except Company.DoesNotExist as exc:
            raise CommandError("Choose an existing active company code.") from exc

        with company_context(company):
            summary = self._seed(company, options["reset_demo_passwords"])

        rendered = ", ".join(f"{name}={count}" for name, count in summary.items())
        self.stdout.write(self.style.SUCCESS(f"Demo data ready for {company.name}: {rendered}"))

    def _assert_safe_database(self):
        database_name = str(connection.settings_dict.get("NAME", ""))
        is_test_database = "memorydb" in database_name or database_name == ":memory:" or database_name.startswith("test_")
        if not settings.DEBUG and not is_test_database:
            raise CommandError("seed_demo is disabled unless DEBUG is enabled or Django is using a test database.")

    def _seed(self, company, reset_passwords):
        today = timezone.localdate()
        # Rebuild only the synthetic catalogue. Protected transaction links
        # are removed from child to parent before deleting demo products.
        SupplierPayment.objects.filter(company=company, reference__startswith=f"{DEMO_PREFIX}-").delete()
        SupplierBill.objects.filter(company=company, purchase_order__number__startswith=f"{DEMO_PREFIX}-").delete()
        GoodsReceipt.objects.filter(company=company, reference__startswith=f"{DEMO_PREFIX}-").delete()
        PurchaseOrder.objects.filter(company=company, number__startswith=f"{DEMO_PREFIX}-").delete()
        Fulfilment.objects.filter(company=company, reference__startswith=f"{DEMO_PREFIX}-").delete()
        SalesOrder.objects.filter(company=company, number__startswith=f"{DEMO_PREFIX}-").delete()
        StockMovement.objects.filter(company=company, reference__startswith=f"{DEMO_PREFIX}-").delete()
        Product.objects.filter(company=company, sku__startswith=f"{DEMO_PREFIX}-").delete()
        centre = self._upsert(
            Centre,
            {"company": company, "code": "DEMO-SME"},
            name="SME Growth Hub",
            description="Demo team supporting growing South African businesses.",
            is_active=True,
        )

        users = {}
        for username, first_name, last_name, role, title in (
            ("demo.ceo", "Naledi", "Molefe", User.Role.CEO, "Managing Director"),
            ("demo.sales", "Aisha", "Naidoo", User.Role.LEAD, "Client Success Lead"),
            ("demo.ops", "Thabo", "Mokoena", User.Role.DIRECTOR, "Operations Director"),
            ("demo.finance", "Lerato", "Khumalo", User.Role.ANALYST, "Finance Analyst"),
        ):
            user, created = User.objects.get_or_create(
                company=company,
                username=username,
                defaults={"email": f"{username}@example.test"},
            )
            user.first_name = first_name
            user.last_name = last_name
            user.email = f"{username}@example.test"
            user.role = role
            user.job_title = title
            user.phone = "+27 11 555 0100"
            user.centre = centre
            user.is_active = True
            if created or reset_passwords:
                user.set_password(DEFAULT_DEMO_PASSWORD)
            user.full_clean()
            user.save()
            users[username] = user
            StaffProfile.objects.update_or_create(
                company=company,
                user=user,
                defaults={"centre": centre, "expertise": title, "is_active": True},
            )
        centre.director = users["demo.ops"]
        centre.save(update_fields=["director", "updated_at"])

        supplier_specs = (
            ("DEMO-SUP-001", "Demo · Mponeng Mining Supplies", "Palesa Dube", "orders@mponeng.example.test", "+27 11 555 1101", "18 Main Reef Road, Johannesburg"),
            ("DEMO-SUP-002", "Demo · Highveld Industrial Equipment", "Megan Jacobs", "sales@highveld.example.test", "+27 13 555 2202", "42 Steelpoort Road, Middelburg"),
            ("DEMO-SUP-003", "Demo · Northern Cape Drilling", "Sibusiso Ndlovu", "dispatch@ncdrilling.example.test", "+27 53 555 3303", "7 Mine Road, Kathu"),
            ("DEMO-SUP-004", "Demo · Ubuntu PPE & Safety", "Refilwe Maseko", "orders@ubuntuppe.example.test", "+27 14 555 4404", "21 Platinum Drive, Rustenburg"),
            ("DEMO-SUP-005", "Demo · Vuka Pumps & Dewatering", "Johan van Wyk", "sales@vukapumps.example.test", "+27 11 555 5505", "88 Industrial Road, Boksburg"),
            ("DEMO-SUP-006", "Demo · African Conveyor Solutions", "Nomsa Cele", "quotes@acs.example.test", "+27 16 555 6606", "9 Foundry Street, Vanderbijlpark"),
            ("DEMO-SUP-007", "Demo · RockTech Ground Support", "Kagiso Molefe", "support@rocktech.example.test", "+27 12 555 7707", "14 Rosslyn Park, Pretoria"),
            ("DEMO-SUP-008", "Demo · MineAir Ventilation", "Anika Botha", "sales@mineair.example.test", "+27 11 555 8808", "31 Isando Road, Kempton Park"),
        )
        suppliers = {}
        for tax_number, name, contact, email, phone, address in supplier_specs:
            suppliers[tax_number] = self._upsert(
                Supplier,
                {"company": company, "tax_number": tax_number},
                name=name,
                contact_person=contact,
                email=email,
                phone=phone,
                address=address,
                notes="[MINING DEMO] Approved mining vendor; payment terms 30 days.",
                is_active=True,
            )

        clients = {}
        for name, sector, owner, notes in (
            ("Demo · Mzansi Fresh Foods", Client.Sector.PRIVATE, "demo.sales", "Growing food producer expanding into Gauteng retail."),
            ("Demo · Ikhaya Community Trust", Client.Sector.NGO, "demo.sales", "Non-profit delivering youth enterprise programmes."),
            ("Demo · Tshwane Digital Works", Client.Sector.PUBLIC, "demo.ceo", "Public-sector digital enablement programme."),
            ("Demo · Vela Manufacturing", Client.Sector.PRIVATE, "demo.ops", "Light manufacturer improving inventory controls."),
        ):
            clients[name] = self._upsert(
                Client,
                {"company": company, "name": name},
                sector=sector,
                ownership="South African owned",
                website="https://example.test",
                notes=f"[SME DEMO] {notes}",
                visibility=Client.Visibility.SHARED,
                centre=centre,
                lead_owner=users[owner],
            )

        contact_specs = (
            ("Lebo Maseko", "lebo.maseko@example.test", "+27 82 555 1001", "Demo · Mzansi Fresh Foods"),
            ("Karin Botha", "karin.botha@example.test", "+27 82 555 1002", "Demo · Mzansi Fresh Foods"),
            ("Zinhle Cele", "zinhle.cele@example.test", "+27 82 555 2001", "Demo · Ikhaya Community Trust"),
            ("Tshepo Modise", "tshepo.modise@example.test", "+27 82 555 3001", "Demo · Tshwane Digital Works"),
            ("Ayanda Khumalo", "ayanda.khumalo@example.test", "+27 82 555 4001", "Demo · Vela Manufacturing"),
        )
        for name, email, mobile, client_name in contact_specs:
            self._upsert(
                MarketingContact,
                {"company": company, "email": email},
                name=name,
                mobile_number=mobile,
                whatsapp_number=mobile,
                source="SME CRM demo",
                client=clients[client_name],
                email_consent=False,
                sms_consent=False,
                whatsapp_consent=False,
                consent_source="No marketing consent recorded (demo)",
                is_active=True,
            )

        products = {}
        product_specs = (
            ("DEMO-PPE-HAT", "Mining Hard Hat with Lamp Bracket", Product.Type.STOCK, "485.00", "315.00", "SANS-compliant hard hat for underground operations."),
            ("DEMO-PPE-BOOT", "Metatarsal Safety Boot", Product.Type.STOCK, "1895.00", "1280.00", "Steel-toe waterproof mining safety boot."),
            ("DEMO-PPE-RESP", "Half-mask Respirator Kit", Product.Type.STOCK, "1450.00", "980.00", "Respirator with particulate and gas cartridges."),
            ("DEMO-PPE-GLOVE", "Impact-resistant Mining Gloves", Product.Type.STOCK, "295.00", "175.00", "High-visibility impact and cut protection gloves."),
            ("DEMO-PPE-OVER", "Reflective Mining Overall", Product.Type.STOCK, "875.00", "540.00", "Flame-resistant two-piece reflective workwear."),
            ("DEMO-DRILL-BIT", "76mm Tapered Drill Bit", Product.Type.STOCK, "4250.00", "3150.00", "Carbide rock drilling bit for development headings."),
            ("DEMO-DRILL-ROD", "3.2m Extension Drill Rod", Product.Type.STOCK, "3680.00", "2740.00", "Heat-treated extension rod for hydraulic rigs."),
            ("DEMO-DRILL-HOSE", "High-pressure Air Hose 20m", Product.Type.STOCK, "2850.00", "1960.00", "Reinforced hose with mining couplings."),
            ("DEMO-GROUND-BOLT", "2.4m Resin Roof Bolt", Product.Type.STOCK, "395.00", "245.00", "High-tensile roof support bolt."),
            ("DEMO-GROUND-RESIN", "Fast-set Resin Capsule", Product.Type.STOCK, "185.00", "112.00", "Two-part roof bolt anchoring capsule."),
            ("DEMO-GROUND-MESH", "Welded Mine Support Mesh", Product.Type.STOCK, "1280.00", "875.00", "2.4 by 1.2 metre underground support mesh."),
            ("DEMO-PUMP-15KW", "15kW Submersible Dewatering Pump", Product.Type.STOCK, "89500.00", "67200.00", "Heavy-duty dirty-water pump for mine sumps."),
            ("DEMO-PUMP-HOSE", "100mm Layflat Dewatering Hose", Product.Type.STOCK, "980.00", "620.00", "Per-metre high-pressure discharge hose."),
            ("DEMO-VENT-FAN", "37kW Auxiliary Ventilation Fan", Product.Type.STOCK, "168500.00", "129000.00", "Flameproof underground auxiliary fan."),
            ("DEMO-VENT-DUCT", "600mm Ventilation Duct 10m", Product.Type.STOCK, "6850.00", "4720.00", "Antistatic flexible ventilation ducting."),
            ("DEMO-CONV-BELT", "900mm Conveyor Belt 20m", Product.Type.STOCK, "74500.00", "56800.00", "Abrasion-resistant conveyor belting."),
            ("DEMO-CONV-IDLER", "Heavy-duty Conveyor Idler", Product.Type.STOCK, "2350.00", "1580.00", "Sealed triple-roll carrying idler."),
            ("DEMO-ELEC-CABLE", "Trailing Cable 35mm 100m", Product.Type.STOCK, "98500.00", "74600.00", "Mining-grade flexible electrical cable."),
            ("DEMO-ELEC-LAMP", "Cap Lamp and Charging Rack Kit", Product.Type.STOCK, "4650.00", "3380.00", "LED cap lamp with individual charging station."),
            ("DEMO-LUBE-HYD", "Hydraulic Oil ISO 68 210L", Product.Type.STOCK, "18400.00", "13600.00", "High-performance anti-wear hydraulic oil."),
            ("DEMO-LUBE-GREASE", "EP2 Mining Grease 18kg", Product.Type.STOCK, "2450.00", "1720.00", "Extreme-pressure grease for mobile equipment."),
            ("DEMO-SPARE-FILTER", "Diesel Equipment Filter Service Kit", Product.Type.STOCK, "6250.00", "4380.00", "Air, fuel and oil filter maintenance kit."),
            ("DEMO-SPARE-BEAR", "Conveyor Pulley Bearing Assembly", Product.Type.STOCK, "14800.00", "10900.00", "Plummer block and sealed spherical bearing."),
            ("DEMO-SAFE-GAS", "Four-gas Personal Detector", Product.Type.STOCK, "15800.00", "11200.00", "Calibrated O2, CO, H2S and LEL detector."),
            ("DEMO-SAFE-TAG", "Lockout Tagout Station", Product.Type.STOCK, "7850.00", "5260.00", "Complete isolation lock and tag station."),
            ("DEMO-SVC-PUMP", "Monthly Pump Maintenance", Product.Type.SERVICE, "28500.00", "16200.00", "Inspection, service and performance report."),
            ("DEMO-SVC-VENT", "Ventilation Survey", Product.Type.SERVICE, "42000.00", "23500.00", "Underground airflow survey and recommendations."),
            ("DEMO-SVC-SAFE", "Underground Safety Training", Product.Type.SERVICE, "18500.00", "9500.00", "Shift team refresher training for twenty people."),
            ("DEMO-SVC-BELT", "Conveyor Belt Splicing", Product.Type.SERVICE, "36000.00", "21800.00", "On-site hot splice including inspection."),
            ("DEMO-SVC-CAL", "Gas Detector Calibration", Product.Type.SERVICE, "1250.00", "620.00", "Certified four-gas instrument calibration."),
        )
        for sku, name, kind, sell, cost, description in product_specs:
            products[sku] = self._upsert(
                Product,
                {"company": company, "sku": sku},
                name=name,
                product_type=kind,
                sales_price=Decimal(sell),
                cost_price=Decimal(cost),
                tax_rate=Decimal("15.00"),
                description=f"[MINING DEMO] {description}",
                is_active=True,
            )

        category = self._upsert(
            InventoryCategory,
            {"company": company, "name": "Demo Mining Consumables & Equipment"},
            description="Mining PPE, consumables, components and operating equipment.",
            is_active=True,
        )
        location = self._upsert(
            StockLocation,
            {"company": company, "code": "DEMO-JHB"},
            name="Demo Mine Central Stores",
            is_active=True,
        )
        InventorySettings.objects.update_or_create(
            company=company,
            defaults={"business_name": "Mining Procurement Demo", "currency": "ZAR", "default_unit": "units", "default_reorder_level": Decimal("10.000"), "low_stock_alerts": True},
        )
        supplier_cycle = tuple(suppliers)
        stock_skus = [sku for sku, _name, kind, *_rest in product_specs if kind == Product.Type.STOCK]
        for index, sku in enumerate(stock_skus):
            supplier_key = supplier_cycle[index % len(supplier_cycle)]
            minimum = Decimal("10.000") if "PPE" in sku or "GROUND" in sku else Decimal("2.000")
            reorder = minimum * Decimal("3")
            ProductInventoryProfile.objects.update_or_create(
                company=company,
                product=products[sku],
                defaults={"category": category, "unit": "units", "preferred_supplier": suppliers[supplier_key], "stock_reference": sku, "created_through_inventory": True},
            )
            ReorderRule.objects.update_or_create(
                company=company,
                product=products[sku],
                location=location,
                defaults={"minimum_quantity": minimum, "reorder_quantity": reorder},
            )

            # Three months of deterministic mine-store activity for every
            # stocked item. This gives the demo meaningful stock history while
            # remaining safe to rerun without creating duplicate movements.
            base_quantity = Decimal("120.000") if minimum >= Decimal("10.000") else Decimal("12.000")
            movement_specs = (
                ("OPEN", StockMovement.Type.RECEIPT, base_quantity, 92 - (index % 9)),
                ("SHIFT-A", StockMovement.Type.ISSUE, (base_quantity * Decimal("0.25")).quantize(Decimal("0.001")), 63 - (index % 11)),
                ("REPLEN", StockMovement.Type.RECEIPT, (base_quantity * Decimal("0.75")).quantize(Decimal("0.001")), 39 - (index % 8)),
                ("SHIFT-B", StockMovement.Type.ISSUE, (base_quantity * Decimal("0.20")).quantize(Decimal("0.001")), 18 - (index % 7)),
            )
            for label, movement_type, quantity, days_ago in movement_specs:
                StockMovement.objects.update_or_create(
                    company=company,
                    reference=f"DEMO-HIST-{index + 1:03d}-{label}",
                    defaults={
                        "product": products[sku],
                        "location": location,
                        "movement_type": movement_type,
                        "quantity": quantity,
                        "unit_cost": products[sku].cost_price,
                        "source_type": "demo_mine_stores",
                        "source_id": index + 1,
                        "occurred_on": today - timedelta(days=days_ago),
                        "created_by": users["demo.ops"],
                    },
                )

        engagement_specs = (
            ("Demo · Retail Expansion Readiness", "Demo · Mzansi Fresh Foods", Engagement.Status.ACTIVE, -45, 75, -3, "demo.sales"),
            ("Demo · Youth Enterprise Bootcamp", "Demo · Ikhaya Community Trust", Engagement.Status.ACTIVE, -20, 40, -6, "demo.sales"),
            ("Demo · Digital Service Blueprint", "Demo · Tshwane Digital Works", Engagement.Status.PROSPECT, 14, 120, -14, "demo.ceo"),
            ("Demo · Inventory Improvement", "Demo · Vela Manufacturing", Engagement.Status.ACTIVE, -60, 30, -9, "demo.ops"),
        )
        engagements = {}
        for title, client_name, status, start_delta, end_delta, contact_delta, owner in engagement_specs:
            engagement = self._upsert(
                Engagement,
                {"company": company, "title": title, "client": clients[client_name]},
                centre=centre,
                lead_owner=users[owner],
                status=status,
                visibility=Engagement.Visibility.SHARED,
                start_date=today + timedelta(days=start_delta),
                end_date=today + timedelta(days=end_delta),
                last_contact=today + timedelta(days=contact_delta),
                notes="[SME DEMO] Dates, ownership and commercial records are aligned.",
            )
            engagement.team_members.set([users[owner], users["demo.finance"]])
            engagements[title] = engagement
            CommunicationLog.objects.update_or_create(
                company=company,
                engagement=engagement,
                summary=f"[SME DEMO] Progress review for {client_name}.",
                defaults={"logged_by": users[owner], "contact_type": CommunicationLog.ContactType.MEETING, "contact_date": engagement.last_contact},
            )

        FinancialRecord.objects.update_or_create(
            company=company,
            engagement=engagements["Demo · Retail Expansion Readiness"],
            description="[SME DEMO] Confirmed workshop and equipment revenue",
            defaults={"record_type": FinancialRecord.RecordType.REVENUE, "amount": Decimal("35648.85"), "date": today - timedelta(days=10), "is_paid": False},
        )
        FinancialRecord.objects.update_or_create(
            company=company,
            engagement=engagements["Demo · Digital Service Blueprint"],
            description="[SME DEMO] Proposal pipeline value",
            defaults={"record_type": FinancialRecord.RecordType.PIPELINE, "amount": Decimal("86250.00"), "date": today, "is_paid": False},
        )

        purchase_order = self._upsert(
            PurchaseOrder,
            {"company": company, "number": "DEMO-PO-0001"},
            supplier=suppliers["DEMO-SUP-002"],
            location=location,
            status=PurchaseOrder.Status.RECEIVED,
            order_date=today - timedelta(days=35),
            expected_date=today - timedelta(days=28),
            notes="[SME DEMO] Laptop and router replenishment.",
            created_by=users["demo.ops"],
        )
        po_lines = []
        purchase_lines = (
            ("DEMO-PPE-HAT", "80.000"), ("DEMO-PPE-BOOT", "60.000"),
            ("DEMO-PPE-GLOVE", "200.000"), ("DEMO-DRILL-BIT", "24.000"),
            ("DEMO-DRILL-ROD", "30.000"), ("DEMO-GROUND-BOLT", "500.000"),
            ("DEMO-GROUND-RESIN", "600.000"), ("DEMO-GROUND-MESH", "80.000"),
            ("DEMO-PUMP-15KW", "3.000"), ("DEMO-VENT-DUCT", "20.000"),
            ("DEMO-CONV-IDLER", "40.000"), ("DEMO-LUBE-GREASE", "50.000"),
            ("DEMO-SAFE-GAS", "12.000"), ("DEMO-SPARE-FILTER", "18.000"),
        )
        for product_key, quantity in purchase_lines:
            unit_cost = products[product_key].cost_price
            line = self._upsert(
                PurchaseOrderLine,
                {"company": company, "purchase_order": purchase_order, "product": products[product_key]},
                description=products[product_key].name,
                quantity=Decimal(quantity),
                unit_cost=Decimal(unit_cost),
                tax_rate=Decimal("15.00"),
                received_quantity=Decimal(quantity),
            )
            po_lines.append(line)
        receipt = self._upsert(
            GoodsReceipt,
            {"company": company, "purchase_order": purchase_order, "reference": "DEMO-GR-0001"},
            received_on=today - timedelta(days=27),
            received_by=users["demo.ops"],
        )
        for line in po_lines:
            GoodsReceiptLine.objects.update_or_create(
                company=company,
                receipt=receipt,
                purchase_order_line=line,
                defaults={"quantity": line.quantity},
            )
            StockMovement.objects.update_or_create(
                company=company,
                product=line.product,
                location=location,
                reference=f"DEMO-GR-0001-{line.product.sku}",
                defaults={"movement_type": StockMovement.Type.RECEIPT, "quantity": line.quantity, "unit_cost": line.unit_cost, "source_type": "demo_goods_receipt", "source_id": receipt.id, "occurred_on": receipt.received_on, "created_by": users["demo.ops"]},
            )
        subtotal = sum((line.line_total for line in po_lines), Decimal("0.00"))
        tax_total = (subtotal * Decimal("0.15")).quantize(Decimal("0.01"))
        supplier_bill = self._upsert(
            SupplierBill,
            {"company": company, "purchase_order": purchase_order},
            supplier_invoice_number="DEMO-CCS-1042",
            bill_date=today - timedelta(days=27),
            due_date=today + timedelta(days=3),
            subtotal=subtotal,
            tax_total=tax_total,
            total=subtotal + tax_total,
            status=SupplierBill.Status.PART_PAID,
            created_by=users["demo.finance"],
        )
        SupplierPayment.objects.update_or_create(
            company=company,
            supplier_bill=supplier_bill,
            reference="DEMO-EFT-PO-0001",
            defaults={"amount": Decimal("50000.00"), "paid_on": today - timedelta(days=5), "recorded_by": users["demo.finance"]},
        )

        sales_order = self._upsert(
            SalesOrder,
            {"company": company, "number": "DEMO-SO-0001"},
            client=clients["Demo · Mzansi Fresh Foods"],
            engagement=engagements["Demo · Retail Expansion Readiness"],
            location=location,
            status=SalesOrder.Status.FULFILLED,
            order_date=today - timedelta(days=18),
            notes="[SME DEMO] Retail expansion starter package.",
            created_by=users["demo.sales"],
        )
        so_lines = []
        for product_key, quantity in (("DEMO-PPE-HAT", "25.000"), ("DEMO-PPE-BOOT", "25.000"), ("DEMO-SVC-SAFE", "1.000")):
            product = products[product_key]
            line = self._upsert(
                SalesOrderLine,
                {"company": company, "sales_order": sales_order, "product": product},
                description=product.name,
                quantity=Decimal(quantity),
                unit_price=product.sales_price,
                tax_rate=product.tax_rate,
                fulfilled_quantity=Decimal(quantity),
            )
            so_lines.append(line)
        fulfilment = self._upsert(
            Fulfilment,
            {"company": company, "sales_order": sales_order, "reference": "DEMO-DEL-0001"},
            fulfilled_on=today - timedelta(days=12),
            fulfilled_by=users["demo.ops"],
        )
        for line in so_lines:
            FulfilmentLine.objects.update_or_create(
                company=company,
                fulfilment=fulfilment,
                sales_order_line=line,
                defaults={"quantity": line.quantity},
            )
            if line.product.product_type == Product.Type.STOCK:
                StockMovement.objects.update_or_create(
                    company=company,
                    product=line.product,
                    location=location,
                    reference=f"DEMO-DEL-0001-{line.product.sku}",
                    defaults={"movement_type": StockMovement.Type.ISSUE, "quantity": line.quantity, "unit_cost": line.product.cost_price, "source_type": "demo_fulfilment", "source_id": fulfilment.id, "occurred_on": fulfilment.fulfilled_on, "created_by": users["demo.ops"]},
                )
        invoice = self._upsert(
            Invoice,
            {"company": company, "number": "DEMO-INV-0001"},
            client=sales_order.client,
            engagement=sales_order.engagement,
            status=Invoice.Status.PART_PAID,
            issue_date=today - timedelta(days=17),
            due_date=today + timedelta(days=13),
            currency="ZAR",
            notes="[SME DEMO] Created from DEMO-SO-0001.",
            created_by=users["demo.finance"],
        )
        for position, line in enumerate(so_lines, start=1):
            InvoiceLine.objects.update_or_create(
                company=company,
                invoice=invoice,
                position=position,
                defaults={"description": line.description, "quantity": line.quantity, "unit_price": line.unit_price, "tax_rate": line.tax_rate},
            )
        Payment.objects.update_or_create(
            company=company,
            invoice=invoice,
            reference="DEMO-EFT-INV-0001",
            defaults={"amount": Decimal("10000.00"), "paid_on": today - timedelta(days=4), "recorded_by": users["demo.finance"]},
        )
        sales_order.invoice = invoice
        sales_order.save(update_fields=["invoice", "updated_at"])

        category_expense = self._upsert(ExpenseCategory, {"company": company, "name": "Demo · Delivery & Logistics"}, is_active=True)
        self._upsert(
            Expense,
            {"company": company, "description": "[SME DEMO] Client equipment delivery", "incurred_on": today - timedelta(days=11)},
            category=category_expense,
            amount=Decimal("1250.00"),
            vat_amount=Decimal("163.04"),
            payment_method=Expense.PaymentMethod.EFT,
            status=Expense.Status.PAID,
            submitted_by=users["demo.ops"],
            client=sales_order.client,
            engagement=sales_order.engagement,
            notes="Delivery supporting DEMO-SO-0001.",
            paid_on=today - timedelta(days=10),
            paid_by=users["demo.finance"],
        )

        contact = MarketingContact.objects.get(company=company, email="tshepo.modise@example.test")
        MarketingLead.objects.update_or_create(
            company=company,
            contact=contact,
            acquisition_source="SME CRM demo referral",
            defaults={"received_date": today - timedelta(days=14), "status": MarketingLead.Status.INTERESTED, "estimated_value": Decimal("86250.00"), "notes": "Aligned to the Digital Service Blueprint prospect.", "owner": users["demo.ceo"], "client": clients["Demo · Tshwane Digital Works"]},
        )

        board = self._upsert(Board, {"company": company, "name": "Demo · Client Delivery"}, description="CRM follow-ups and delivery work.", owner=users["demo.sales"])
        columns = {}
        for position, name in enumerate(("To do", "In progress", "Done")):
            columns[name] = self._upsert(BoardColumn, {"company": company, "board": board, "name": name}, position=position)
        self._upsert(
            Task,
            {"company": company, "board": board, "title": "[SME DEMO] Confirm rollout dates"},
            column=columns["In progress"],
            description="Confirm store rollout dates with Lebo Maseko.",
            priority=Task.Priority.HIGH,
            position=0,
            creator=users["demo.sales"],
            assignee=users["demo.sales"],
            client=sales_order.client,
            engagement=sales_order.engagement,
            due_date=today + timedelta(days=5),
        )
        self._upsert(
            Alert,
            {"company": company, "title": "[SME DEMO] Supplier bill due soon"},
            description=f"{supplier_bill.supplier_invoice_number} has an outstanding balance of R{supplier_bill.balance_due:,.2f}.",
            alert_type=Alert.AlertType.PAYMENT_DUE,
            severity=Alert.Severity.HIGH,
            engagement=sales_order.engagement,
            client=sales_order.client,
            is_resolved=False,
        )

        return {
            "users": len(users),
            "suppliers": len(suppliers),
            "customers": len(clients),
            "contacts": len(contact_specs),
            "products_services": len(products),
            "stock_movements": StockMovement.objects.filter(
                company=company, reference__startswith=f"{DEMO_PREFIX}-"
            ).count(),
            "purchase_orders": 1,
            "sales_orders": 1,
            "invoices": 1,
        }

    @staticmethod
    def _upsert(model, lookup, **defaults):
        instance, _ = model.objects.update_or_create(**lookup, defaults=defaults)
        instance.full_clean()
        instance.save()
        return instance
