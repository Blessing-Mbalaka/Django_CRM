from apps.accounts.test_helpers import verified_user
from django.test import TestCase

from apps.accounts.models import User
from functionalities.crm_core.navigation import SME_ICON_PATHS


class AcademyToolNavigationTests(TestCase):
    def setUp(self):
        self.user = verified_user(User.objects,username="academy-tool-navigation", role=User.Role.DIRECTOR)
        self.client.force_login(self.user)

    def test_business_tools_contains_ordered_primary_apps_and_sme_bot(self):
        response = self.client.get("/academy/")

        tools = response.context["academy_tools"]
        self.assertEqual(
            [(item["label"], item["url"]) for item in tools],
            [
                ("Invoicing", "/billing/"),
                ("Inventory", "/inventory/"),
                ("Project Management", "/tasks/"),
                ("Marketing", "/growth/"),
                ("CRM", "/clients/"),
                ("Documents", "/documents/"),
                ("SME Bot & Agent Studio", "/ai/studio/"),
            ],
        )
        secondary_labels = {
            "Engagements", "Accounting", "Payroll Management", "System Admin",
            "Business Diagnostic", "API Explorer",
        }
        self.assertTrue(secondary_labels.isdisjoint(item["label"] for item in tools))
        self.assertContains(response, 'data-href="/find-smes/"', count=1)
        self.assertContains(response, '<span>Networking</span>', html=True)
        self.assertEqual(response.context['networking_navigation'][0]['svg_path'], SME_ICON_PATHS['bi-globe2'])
