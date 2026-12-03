from apps.accounts.test_helpers import mark_fixture_verified
from django.core.management import call_command
from django.test import TestCase, override_settings

from apps.accounts.models import User
from apps.clients.models import Client
from apps.engagements.models import Engagement


@override_settings(DEBUG=True)
class AuthenticatedPageSmokeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", verbosity=0)
        cls.user = mark_fixture_verified(User.objects.get(username="demo.ceo"))
        cls.client_record = Client.objects.get(name="Demo · Mzansi Fresh Foods")
        cls.engagement = Engagement.objects.get(title="Demo · Retail Expansion Readiness")

    def setUp(self):
        self.client.force_login(self.user)

    def test_all_discoverable_authenticated_pages_render(self):
        routes = (
            "/", "/dashboard/", "/staff/", "/staff/new/", "/departments/", "/departments/new/",
            "/clients/", "/clients/new/", "/engagements/", "/engagements/new/", "/finance/", "/finance/new/",
            "/alerts/", "/alerts/new/", "/communication/", "/communication/log/", "/system-admin/", "/ai/",
            "/documents/", "/tasks/", "/billing/", "/expenses/", "/products/", "/inventory/", "/purchasing/",
            "/sales/", "/accounting/", "/payroll/", "/academy/", "/growth/", "/api/", "/api/v1/",
        )
        failures = []
        for route in routes:
            response = self.client.get(route, follow=True)
            if response.status_code != 200:
                failures.append((route, response.status_code))
        self.assertEqual(failures, [])

    def test_seeded_object_pages_and_supplier_api_render(self):
        routes = (
            f"/clients/{self.client_record.pk}/",
            f"/clients/{self.client_record.pk}/edit/",
            f"/engagements/{self.engagement.pk}/",
            f"/engagements/{self.engagement.pk}/edit/",
            "/api/v1/suppliers/",
            "/api/v1/purchase-orders/",
        )
        for route in routes:
            with self.subTest(route=route):
                self.assertEqual(self.client.get(route).status_code, 200)

        suppliers = self.client.get("/api/v1/suppliers/").json()
        rows = suppliers.get("results", suppliers)
        self.assertTrue(any(row["name"] == "Demo · Mponeng Mining Supplies" for row in rows))
