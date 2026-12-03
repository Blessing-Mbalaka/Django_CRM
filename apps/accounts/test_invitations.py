import re
from datetime import timedelta

from django.core import mail
from django.test import TestCase, Client, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.authtoken.models import Token

from apps.companies.models import Company, EmailNotification
from apps.companies.tenancy import company_context
from .models import User, EmployeeInvitation
from .test_helpers import verified_user
from .invitations import accept_invitation, find_invitation, issue_invitation


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', TESTING_NOTIFICATIONS=True,
                   TRANSACTIONAL_EMAILS_ENABLED=True, PUBLIC_APP_URL='http://testserver')
class EmployeeInvitationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = Company.objects.create(name='Invitation Alpha', slug='invite-alpha')
        cls.b = Company.objects.create(name='Invitation Bravo', slug='invite-bravo')
        with company_context(cls.a):
            cls.admin = verified_user(User.objects, username='owner', role='admin')
            cls.staff = verified_user(User.objects, username='staff', role='staff')
        with company_context(cls.b):
            cls.other = verified_user(User.objects, username='owner', role='admin')

    def invite(self, role='staff'):
        self.client.force_login(self.admin)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post('/accounts/team/', {'first_name': 'Invited', 'last_name': 'Employee',
                'email': 'employee@example.test', 'username': 'employee', 'role': role,
                'company': self.b.pk, 'is_superuser': True, 'is_staff': True, 'password1': 'Admin-Must-Not-Set-937!'})
        self.assertRedirects(response, '/accounts/team/')
        user = User.all_companies.get(company=self.a, username='employee')
        invitation = EmployeeInvitation.all_companies.get(user=user)
        token = re.search(r'/accounts/invitations/([^/]+)/', mail.outbox[-1].body).group(1)
        return user, invitation, token

    def test_admin_selects_role_email_is_branded_and_no_password_or_platform_rights(self):
        user, invitation, token = self.invite('director')
        self.assertEqual(user.role, 'director')
        self.assertEqual(user.company_id, self.a.pk)
        self.assertTrue(user.invitation_pending)
        self.assertFalse(user.has_usable_password())
        self.assertFalse(user.has_verified_access)
        self.assertFalse(user.is_superuser)
        self.assertFalse(user.is_staff)
        self.assertNotIn(token, invitation.token_hash)
        self.assertIn(self.a.name, mail.outbox[-1].subject)
        self.assertIn('Department Director', mail.outbox[-1].body)
        self.assertNotIn('Admin-Must-Not-Set', mail.outbox[-1].body)
        notification = EmailNotification.all_companies.get(kind='employee_invitation')
        self.assertNotIn(token, notification.html_body)

    def test_get_does_not_accept_post_sets_password_verifies_and_preserves_role(self):
        user, invitation, token = self.invite('analyst')
        browser = Client()
        url = f'/accounts/invitations/{token}/'
        response = browser.get(url)
        self.assertContains(response, 'Join Invitation Alpha')
        self.assertEqual(response['Referrer-Policy'], 'same-origin')
        user.refresh_from_db(); self.assertTrue(user.invitation_pending)
        self.assertContains(browser.post(url, {'new_password1': 'Employee-Own-Password-937!',
            'new_password2': 'Employee-Own-Password-937!', 'role': 'admin', 'company': self.b.pk}), 'Invitation accepted')
        user.refresh_from_db()
        self.assertEqual(user.role, 'analyst')
        self.assertEqual(user.company_id, self.a.pk)
        self.assertFalse(user.invitation_pending)
        self.assertTrue(user.has_verified_access)
        self.assertTrue(user.check_password('Employee-Own-Password-937!'))
        self.assertNotIn('_auth_user_id', browser.session)
        self.assertEqual(browser.post('/accounts/login/', {'company': self.a.slug, 'username': 'employee',
            'password': 'Employee-Own-Password-937!'}).url, '/academy/')
        self.assertContains(Client().post(url), 'Invitation unavailable')

    def test_weak_password_and_csrf_rejected(self):
        user, invitation, token = self.invite()
        url = f'/accounts/invitations/{token}/'
        self.assertContains(Client().post(url, {'new_password1': '123', 'new_password2': '123'}), 'too short')
        self.assertEqual(Client(enforce_csrf_checks=True).post(url, {'new_password1': 'Employee-Own-937!', 'new_password2': 'Employee-Own-937!'}).status_code, 403)
        user.refresh_from_db(); self.assertFalse(user.has_usable_password())

    def test_expiry_tamper_company_user_email_role_and_cancellation_invalidate(self):
        user, invitation, token = self.invite()
        self.assertFalse(accept_invitation('x'*43, 'Employee-Own-Password-937!'))
        for field, value in [('expires_at', timezone.now()-timedelta(seconds=1)), ('company_id', self.b.pk), ('cancelled_at', timezone.now())]:
            original = getattr(invitation, field)
            EmployeeInvitation.all_companies.filter(pk=invitation.pk).update(**{field: value})
            self.assertFalse(accept_invitation(token, 'Employee-Own-Password-937!'))
            EmployeeInvitation.all_companies.filter(pk=invitation.pk).update(**{field: original})
        for field, value in [('is_active', False), ('email', 'changed@example.test'), ('role', 'admin')]:
            original = getattr(user, field)
            User.all_companies.filter(pk=user.pk).update(**{field: value})
            self.assertFalse(accept_invitation(token, 'Employee-Own-Password-937!'))
            User.all_companies.filter(pk=user.pk).update(**{field: original})
        self.a.is_active=False; self.a.save()
        self.assertFalse(accept_invitation(token, 'Employee-Own-Password-937!'))

    def test_resend_rotates_link_cooldown_and_cancel_blocks_acceptance(self):
        user, invitation, token = self.invite()
        self.client.post(f'/accounts/team/{user.pk}/invitation/', {'action': 'resend'})
        self.assertEqual(EmployeeInvitation.all_companies.filter(user=user).count(), 1)
        EmployeeInvitation.all_companies.filter(pk=invitation.pk).update(created_at=timezone.now()-timedelta(minutes=2))
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f'/accounts/team/{user.pk}/invitation/', {'action': 'resend'})
        fresh = re.search(r'/accounts/invitations/([^/]+)/', mail.outbox[-1].body).group(1)
        self.assertNotEqual(token, fresh)
        self.assertFalse(accept_invitation(token, 'Employee-Own-Password-937!'))
        self.client.post(f'/accounts/team/{user.pk}/invitation/', {'action': 'cancel'})
        self.assertFalse(accept_invitation(fresh, 'Employee-Own-Password-937!'))
        user.refresh_from_db(); self.assertFalse(user.is_active)

    def test_staff_cannot_invite_and_other_company_cannot_resend_or_cancel(self):
        user, invitation, token = self.invite()
        self.client.force_login(self.staff)
        self.assertEqual(self.client.post('/accounts/team/', {'email': 'bad@example.test'}).status_code, 403)
        self.client.force_login(self.other)
        for action in ['resend', 'cancel']:
            self.assertEqual(self.client.post(f'/accounts/team/{user.pk}/invitation/', {'action': action}).status_code, 404)

    def test_duplicate_email_does_not_create_second_account(self):
        self.invite()
        self.assertContains(self.client.post('/accounts/team/', {'username': 'another', 'email': 'EMPLOYEE@example.test', 'role': 'staff'}), 'already has an account')
        self.assertEqual(User.all_companies.filter(company=self.a, email__iexact='employee@example.test').count(), 1)

    def test_invitation_limit_and_csrf_on_admin_actions(self):
        user, invitation, token = self.invite()
        csrf_client=Client(enforce_csrf_checks=True);csrf_client.force_login(self.admin)
        self.assertEqual(csrf_client.post(f'/accounts/team/{user.pk}/invitation/', {'action':'cancel'}).status_code,403)
        EmployeeInvitation.all_companies.bulk_create([EmployeeInvitation(company=self.a,user=user,invited_by=self.admin,
            email=user.email,role=user.role,token_hash=f'{i:064x}',verification_version=0,
            expires_at=timezone.now()+timedelta(days=3)) for i in range(29)])
        response=self.client.post('/accounts/team/', {'username':'limited','email':'limited@example.test','role':'staff'})
        self.assertContains(response,'hourly invitation limit')
        self.assertFalse(User.all_companies.filter(company=self.a,username='limited').exists())

    def test_rollback_sends_no_invitation_and_failed_mail_is_retryable(self):
        from django.db import transaction
        from unittest.mock import patch
        self.client.force_login(self.admin)
        with self.captureOnCommitCallbacks(execute=True):
            try:
                with transaction.atomic(),company_context(self.a):
                    user=User.objects.create_user(username='rolled-back', email='rollback@example.test',invitation_pending=True)
                    issue_invitation(user,inviter=self.admin,origin='http://testserver')
                    raise ValueError('rollback')
            except ValueError:pass
        self.assertFalse(EmployeeInvitation.all_companies.exists())
        self.assertEqual(len(mail.outbox),0)
        with patch('apps.companies.notifications.send_company_email',side_effect=RuntimeError('SMTP unavailable')):
            with self.captureOnCommitCallbacks(execute=True):
                self.client.post('/accounts/team/',{'username':'retry','email':'retry@example.test','role':'staff'})
        notification=EmailNotification.all_companies.get(kind='employee_invitation')
        self.assertEqual(notification.status,'failed')
        user=User.all_companies.get(username='retry');self.assertTrue(user.invitation_pending)

    def test_pending_invite_cannot_bypass_through_verification_password_or_token(self):
        user, invitation, token = self.invite()
        user.verified_email=user.email; user.email_verified_at=timezone.now();user.set_password('Other-Password-937!');user.save()
        browser=Client();browser.force_login(user)
        self.assertEqual(browser.get('/academy/').url, '/accounts/verification-required/')
        api=Client(HTTP_AUTHORIZATION='Token '+Token.objects.create(user=user).key)
        self.assertEqual(api.get('/api/v1/academy/courses/').status_code, 403)


class FinancialRoleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.company = Company.objects.create(name='Role matrix', slug='role-matrix')
        cls.users = {}
        with company_context(cls.company):
            for role, label in User.Role.choices:
                cls.users[role] = verified_user(User.objects, username=role, role=role)

    def test_every_sensitive_api_list_for_every_role_and_both_api_versions(self):
        from apps.api.urls import router
        from .access_policy import FINANCIAL_APPS
        for role, user in self.users.items():
            api=APIClient();api.force_authenticate(user)
            for prefix, viewset, basename in router.registry:
                app=viewset.__module__.split('.')[1]
                if app not in FINANCIAL_APPS | {'payroll'}: continue
                for version in ['/api/', '/api/v1/']:
                    with self.subTest(role=role, route=prefix, version=version):
                        result=api.get(version+prefix+'/')
                        allowed=role in (('admin','dean') if app=='payroll' else ('admin','dean','director'))
                        self.assertEqual(result.status_code, 200 if allowed else 403)
                        if not allowed:
                            if hasattr(viewset, 'retrieve'):
                                self.assertEqual(api.get(version+prefix+'/999999/').status_code,403)
                            self.assertEqual(api.post(version+prefix+'/',{},format='json').status_code,403)

    def test_sensitive_pages_reports_and_exports_denied_session_and_token(self):
        from .access_policy import FINANCIAL_APPS
        for role in ['staff','analyst','lead']:
            user=self.users[role]
            browser=Client();browser.force_login(user)
            api=Client(HTTP_AUTHORIZATION='Token '+Token.objects.create(user=user).key)
            for url in ['/accounting/','/payroll/','/finance/','/billing/','/analytics/','/ai/', '/inventory/','/products/','/purchasing/','/sales/']:
                with self.subTest(role=role, url=url):self.assertEqual(browser.get(url).status_code,403)
            for version in ['/api/', '/api/v1/']:
                for route in ['accounts/','payroll-employees/','analytics/','inventory/report-csv/?report=stock-valuation']:
                    response=api.get(version+route)
                    self.assertEqual(response.status_code,403)
            self.assertEqual(browser.get('/academy/').status_code,200)
            self.assertEqual(browser.get('/tasks/').status_code,200)

    def test_denied_roles_cannot_write_or_self_promote_and_navigation_hides_tools(self):
        from functionalities.crm_core.navigation import get_crm_navigation, get_suite_navigation, get_academy_primary_tools
        for role in ['staff','analyst','lead']:
            user=self.users[role];api=APIClient();api.force_authenticate(user)
            for method in ['post','put','patch','delete']:
                for path in ['/api/v1/accounts/','/api/v1/payroll-employees/']:
                    response=getattr(api,method)(path,{},format='json')
                    self.assertEqual(response.status_code,403)
            self.assertEqual(api.patch(f'/api/v1/users/{user.pk}/',{'role':'admin'},format='json').status_code,403)
            items=get_academy_primary_tools(user)
            for group in get_crm_navigation(user)+get_suite_navigation(user):items+=group['items']
            self.assertNotIn('/payroll/',[item['url'] for item in items])
            self.assertNotIn('/accounting/',[item['url'] for item in items])
            self.assertNotIn('/inventory/',[item['url'] for item in items])

    def test_employee_expenses_are_personal_and_cannot_be_approved_by_staff(self):
        from apps.expenses.models import Expense,ExpenseCategory
        with company_context(self.company):
            from .models import UserToolAccess
            UserToolAccess.objects.create(user=self.users['staff'],tool='expenses',level='manage',granted_by=self.users['dean'])
            category=ExpenseCategory.objects.create(name='Travel')
            own=Expense.objects.create(category=category,description='My claim',amount=20,submitted_by=self.users['staff'])
            private=Expense.objects.create(category=category,description='Private executive claim',amount=900,submitted_by=self.users['dean'])
        browser=Client();browser.force_login(self.users['staff'])
        response=browser.get('/api/v1/expenses/')
        self.assertContains(response,'My claim');self.assertNotContains(response,'Private executive claim')
        for method in ['get','patch','delete']:
            response=browser.generic(method.upper(),f'/api/v1/expenses/{private.pk}/',data='{}',content_type='application/json')
            self.assertEqual(response.status_code,404)
        self.assertEqual(browser.post(f'/api/v1/expenses/{own.pk}/approve/').status_code,403)

    def test_financial_admin_pages_do_not_bypass_role_policy(self):
        user=self.users['staff'];user.is_staff=True;user.save(update_fields=['is_staff'])
        browser=Client();browser.force_login(user)
        for path in ['/admin/accounting/account/','/admin/payroll/payrun/',
                     '/admin/autocomplete/?app_label=accounting&model_name=journalline&field_name=account']:
            self.assertEqual(browser.get(path).status_code,403)
