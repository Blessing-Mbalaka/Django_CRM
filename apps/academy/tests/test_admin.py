from apps.accounts.test_helpers import verified_superuser
from django.contrib import admin
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.academy.models import Course, CourseModule, FundingOpportunity, LearningPath


class AcademyAdminTests(TestCase):
    def setUp(self):
        self.admin_user = verified_superuser(User.objects,
            username='academy-admin',
            email='academy-admin@example.com',
            password='test-pass-123',
        )
        self.client.force_login(self.admin_user)

    def test_academy_content_models_are_registered(self):
        self.assertIn(LearningPath, admin.site._registry)
        self.assertIn(Course, admin.site._registry)

    def test_course_add_page_exposes_inline_modules(self):
        response = self.client.get(reverse('admin:academy_course_add'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Course modules')
        self.assertContains(response, 'Video url')
        self.assertContains(response, 'Module type')

    def test_module_admin_is_not_a_separate_top_level_screen(self):
        self.assertNotIn(CourseModule, admin.site._registry)

    def test_funding_admin_exposes_csv_template_and_import(self):
        changelist = self.client.get(reverse('admin:academy_fundingopportunity_changelist'))
        template = self.client.get(reverse('admin:academy_fundingopportunity_csv_template'))
        importer = self.client.get(reverse('admin:academy_fundingopportunity_import_csv'))

        self.assertEqual(changelist.status_code, 200)
        self.assertContains(changelist, 'Import CSV')
        self.assertEqual(template.status_code, 200)
        self.assertIn('text/csv', template['Content-Type'])
        self.assertEqual(importer.status_code, 200)
        self.assertIn(FundingOpportunity, admin.site._registry)
