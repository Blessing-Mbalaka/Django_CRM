from django.test import TestCase
from apps.companies.models import Company
from apps.companies.tenancy import company_context
from .models import User, CompanyToolAccess, UserToolAccess
from .test_helpers import verified_user
from .forms import CompanyRegistrationForm, MentorRegistrationForm
from .access_policy import tool_level


class PMWorkflowTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(name='Test SME', slug='pm-test')
        with company_context(self.company):
            self.owner = verified_user(User.objects, username='pm-owner', role='admin')
            self.staff = verified_user(User.objects, username='pm-staff', role='staff')
        self.client.force_login(self.owner)

    def test_signup_only_requests_four_fields(self):
        for form in (CompanyRegistrationForm(), MentorRegistrationForm()):
            self.assertEqual(set(form.fields), {'username', 'email', 'password1', 'password2'})

    def test_profile_gate_covers_pages_and_api_and_allows_profile(self):
        self.owner.profile_completion_required = True
        self.owner.save()
        self.assertRedirects(self.client.get('/academy/'), '/accounts/profile/', fetch_redirect_response=False)
        response = self.client.get('/api/v1/academy/courses/')
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()['code'], 'profile_completion_required')
        self.assertEqual(self.client.get('/accounts/profile/').status_code, 200)
        self.client.post('/accounts/profile/', {'email': self.owner.email})
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.profile_completion_required)

    def test_company_ceiling_caps_owner_and_staff_overrides(self):
        CompanyToolAccess.objects.create(company=self.company, tool='inventory', level='none')
        UserToolAccess.all_companies.create(company=self.company, user=self.staff, tool='inventory', level='manage', granted_by=self.owner)
        self.assertEqual(tool_level(self.owner, 'inventory'), 'none')
        self.assertEqual(tool_level(self.staff, 'inventory'), 'none')
        CompanyToolAccess.objects.filter(company=self.company).update(level='view')
        self.assertEqual(tool_level(self.staff, 'inventory'), 'view')

    def test_bot_is_independent_of_financial_ai_permission(self):
        self.assertEqual(tool_level(self.staff, 'ai'), 'none')
        self.assertNotEqual(tool_level(self.staff, 'bot'), 'none')
        CompanyToolAccess.objects.create(company=self.company, tool='bot', level='none')
        self.assertEqual(tool_level(self.staff, 'bot'), 'none')
        self.assertEqual(self.client.get('/api/v1/ai/studio/page-bots/context/?path=/academy/').status_code, 403)

    def test_company_admin_cannot_access_plan_controls(self):
        self.assertEqual(self.client.get('/admin/companies/company/').status_code, 302)

    def test_complete_profile_unlocks_workspace(self):
        self.owner.profile_completion_required = True
        self.owner.save()
        response = self.client.post('/accounts/profile/', {'first_name':'Test', 'last_name':'Owner', 'email':self.owner.email,
            'name':'Completed SME', 'industry':'Services', 'years_of_operation':0, 'interests':'Marketing', 'location':'Centurion'})
        self.assertEqual(response.status_code, 302)
        self.owner.refresh_from_db()
        self.assertFalse(self.owner.profile_completion_required)
        self.company.refresh_from_db()
        self.assertEqual(self.company.name, 'Completed SME')

    def test_company_plan_is_platform_only(self):
        response = self.client.post(f'/accounts/platform-companies/{self.company.pk}/tools/', {'bot':'none'})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(CompanyToolAccess.objects.exists())

    def test_platform_course_assignment_preserves_enrolments(self):
        from apps.academy.models import Course, LearningPath, CourseEnrollment
        from .access_policy import TOOLS
        self.owner.is_superuser = True
        self.owner.save()
        path = LearningPath.objects.create(slug='pm-path', title='Business skills')
        course = Course.objects.create(slug='pm-course', title='Planning', path=path, duration_minutes=30, is_published=True)
        data = {tool:'manage' for tool in TOOLS}
        data.update(courses=[course.pk], inventory='none')
        url = f'/accounts/platform-companies/{self.company.pk}/tools/'
        for _ in range(2):
            self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(CourseEnrollment.all_companies.filter(company=self.company, course=course).count(), 2)
        self.assertEqual(tool_level(self.staff, 'inventory'), 'none')

    def test_pdf_serializer_uses_configured_storage_and_validates_extension(self):
        from apps.academy.models import CourseModule
        from apps.academy.serializers import CourseModuleSerializer
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.core.exceptions import ValidationError
        module = CourseModule(resource_file='academy/modules/planning.pdf')
        self.assertEqual(CourseModuleSerializer(module).data['pdf_url'], module.resource_file.url)
        field = CourseModule._meta.get_field('resource_file')
        with self.assertRaises(ValidationError):
            field.run_validators(SimpleUploadedFile('unsafe.html', b'<html>'))

    def test_bot_configuration_does_not_require_financial_ai_access(self):
        UserToolAccess.all_companies.create(company=self.company, user=self.owner, tool='ai', level='none', granted_by=self.owner)
        self.assertEqual(self.client.get('/academy/bot-settings/').status_code, 200)
        self.assertEqual(self.client.get('/api/v1/ai/studio/page-bots/configuration/').status_code, 200)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get('/academy/bot-settings/').status_code, 403)

    def test_bots_on_independent_business_layouts_and_profile(self):
        for route in ['/tasks/', '/inventory/', '/growth/', '/billing/', '/accounts/profile/']:
            with self.subTest(route=route):
                response = self.client.get(route, follow=True)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'id="sme-page-bot"', count=1)
        response = self.client.get('/api/v1/ai/studio/page-bots/context/?path=/accounts/profile/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['page'], 'general')
