from apps.accounts.test_helpers import verified_user
from django.contrib.staticfiles import finders
from django.core.management import call_command
from django.test import TestCase, override_settings
from io import StringIO

from .models import User
from jbs_crm.settings import development


@override_settings(DEBUG=True)
class DevelopmentLoginPageTests(TestCase):
    def test_local_theme_stylesheet_is_served(self):
        self.assertTrue(development.DEBUG)
        self.assertIsNotNone(finders.find('css/uj_theme.css'))

    def test_login_page_does_not_expose_demo_accounts_in_development(self):
        response = self.client.get('/accounts/login/')
        self.assertNotContains(response, 'Demo accounts')
        self.assertNotContains(response, 'JBS@2026!')
        self.assertContains(response, 'Apply as a mentor')

    @override_settings(DEBUG=False)
    def test_login_page_never_exposes_demo_credentials_outside_development(self):
        response = self.client.get('/accounts/login/')

        self.assertNotContains(response, 'Demo accounts')
        self.assertNotContains(response, 'JBS@2026!')


@override_settings(DEBUG=True)
class SeedUsersCommandTests(TestCase):
    def test_reset_demo_passwords_restores_existing_test_account(self):
        user = verified_user(User.objects,
            username='ndlamini', password='changed-password', first_name='Nomsa',
            last_name='Dlamini', role=User.Role.CEO,
        )

        call_command('seed_users', reset_demo_passwords=True, verbosity=0, stdout=StringIO())

        user.refresh_from_db()
        self.assertTrue(user.check_password('JBS@2026!'))
