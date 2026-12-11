from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.accounts.test_helpers import verified_superuser, verified_user
from apps.companies.models import Company
from apps.companies.tenancy import company_context
from functionalities.crm_core.navigation import get_platform_navigation


class PlatformNavigationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.platform = verified_superuser(User.objects, username='navigation-platform', password=None)
        cls.company = Company.objects.create(name='Navigation company', slug='navigation-company')
        with company_context(cls.company):
            cls.owner = verified_user(User.objects, username='navigation-owner', role='admin', password=None)
            cls.employee = verified_user(User.objects, username='navigation-employee', password=None)
        cls.original_owner = verified_user(User.objects, username='original-company-owner', role='admin', password=None)

    def test_superadmin_can_find_platform_controls_from_academy_and_crm(self):
        self.client.force_login(self.platform)
        academy = self.client.get(reverse('academy:index'))
        self.assertContains(academy, 'data-href="/accounts/platform-companies/"', count=1)
        self.assertContains(academy, '<span>Manage companies</span>', html=True)
        self.assertContains(academy, 'data-href="/accounts/platform-users/"', count=1)
        crm = self.client.get(reverse('clients:list'))
        self.assertContains(crm, 'href="/accounts/platform-companies/"', count=1)
        self.assertContains(crm, 'href="/accounts/platform-users/"', count=1)

    def test_platform_pages_keep_the_superadmin_sidebar(self):
        self.client.force_login(self.platform)
        routes = [reverse('accounts:platform_companies'), reverse('accounts:platform_users'),
                  reverse('accounts:company_plan_access', args=[self.company.pk]),
                  reverse('accounts:profile'), reverse('accounts:change_password')]
        for route in routes:
            with self.subTest(route=route):
                response = self.client.get(route)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'id="crmSidebar"', count=1)
                sidebar = response.content.decode().split('<aside class="crm-sidebar"', 1)[1].split('</aside>', 1)[0]
                self.assertIn('href="/accounts/platform-companies/"', sidebar)
                self.assertIn('href="/accounts/platform-users/"', sidebar)

    def test_company_owners_keep_team_controls_without_platform_links(self):
        for owner in [self.owner, self.original_owner]:
            with self.subTest(owner=owner.username):
                self.assertEqual(get_platform_navigation(owner), [])
                self.client.force_login(owner)
                response = self.client.get(reverse('academy:index'))
                self.assertContains(response, 'data-href="/accounts/team/"')
                self.assertNotContains(response, 'data-href="/accounts/platform-companies/"')
                self.assertNotContains(response, 'data-href="/accounts/platform-users/"')

    def test_staff_receive_neither_team_admin_nor_platform_links(self):
        self.client.force_login(self.employee)
        response = self.client.get(reverse('academy:index'))
        for path in ['/accounts/team/', '/accounts/platform-companies/', '/accounts/platform-users/']:
            self.assertNotContains(response, 'data-href="' + path + '"')

    def test_owner_cannot_open_platform_account_or_plan_pages_directly(self):
        self.client.force_login(self.owner)
        for route in [reverse('accounts:platform_users'), reverse('accounts:platform_companies'),
                      reverse('accounts:company_plan_access', args=[self.company.pk])]:
            with self.subTest(route=route):
                self.assertEqual(self.client.get(route).status_code, 403)
