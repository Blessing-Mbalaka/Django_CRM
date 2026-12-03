"""Shared content transfer must preserve identities, tenants and production edits."""
import importlib.util
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.accounts.models import User
from apps.academy.models import Course, CourseModule, LearningPath
from apps.find_smes.models import BusinessListing


spec = importlib.util.spec_from_file_location(
    'public_catalog_transfer', Path(settings.BASE_DIR) / 'scripts/transfer_public_catalog.py')
transfer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(transfer)


def source_row(label, source_id, **values):
    model = transfer.model_for(label)
    constructor = {}
    for field in transfer.content_fields(model):
        if field.name in values:
            constructor[field.attname] = values[field.name]
    obj = model(**constructor)
    return {'source_id': source_id,
            'fields': {field.name: getattr(obj, field.attname)
                       for field in transfer.content_fields(model)}}


def bundle():
    records = {
        'academy.learningpath': [source_row('academy.learningpath', 55,
            slug='catalog-path', title='Public curriculum', business_stage='build',
            is_published=True)],
        'academy.course': [source_row('academy.course', 1, path=55,
            slug='catalog-course', title='Cash flow', description='Manage working capital.',
            instructor_name='Public catalogue', duration_minutes=30, is_published=True)],
        'academy.coursemodule': [source_row('academy.coursemodule', 1, course=1,
            title='Getting started', module_type='article', body='Course content.', is_published=True)],
        'find_smes.businesslisting': [source_row('find_smes.businesslisting', 1,
            source_key='catalog-business:1', fingerprint='a' * 64,
            name='Directory business', latitude=-25.7, longitude=28.2,
            province='Gauteng', service='Consulting')],
    }
    payload = {'format': transfer.FORMAT,
               'tables': [{'model': label, 'rows': records.get(label, [])}
                          for label, _ in transfer.SPECS]}
    return {'payload': payload, 'payload_sha256': transfer.digest(payload)}


class CatalogTransferTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username='existing-production-operator', email='operator@example.test',
            password='Preserve-this-test-password-904!')
        self.existing_path = LearningPath.objects.create(
            slug='existing-path', title='Keep production path', business_stage='build')
        self.existing_course = Course.objects.create(
            path=self.existing_path, slug='existing-course', title='Keep production course',
            description='Existing content.', instructor_name='Existing instructor', duration_minutes=45)
        self.original_users = list(User.all_companies.order_by('pk').values())

    def test_import_remaps_ids_without_creating_users_or_company_listings(self):
        transfer.import_catalog(bundle(), apply=True)
        imported = Course.objects.get(slug='catalog-course')
        self.assertNotEqual(imported.pk, 1)
        self.assertEqual(imported.path.slug, 'catalog-path')
        self.assertEqual(CourseModule.objects.get(title='Getting started').course_id, imported.pk)
        listing = BusinessListing.objects.get(source_key='catalog-business:1')
        self.assertIsNone(listing.company_id)
        self.assertIsNone(listing.uploaded_by_id)
        self.assertEqual(list(User.all_companies.order_by('pk').values()), self.original_users)

    def test_rerun_preserves_production_edits_and_does_not_duplicate(self):
        transfer.import_catalog(bundle(), apply=True)
        course = Course.objects.get(slug='catalog-course')
        course.title = 'Edited on production'
        course.save(update_fields=['title'])
        summary = transfer.import_catalog(bundle(), apply=True)
        course.refresh_from_db()
        self.assertEqual(course.title, 'Edited on production')
        self.assertEqual(Course.objects.filter(slug='catalog-course').count(), 1)
        self.assertEqual(CourseModule.objects.filter(course=course).count(), 1)
        self.assertEqual(BusinessListing.objects.count(), 1)
        self.assertTrue(all(row['created'] == 0 for row in summary.values()))

    def test_preview_rolls_back_all_imported_content(self):
        summary = transfer.import_catalog(bundle(), apply=False)
        self.assertEqual(summary['academy.course']['created'], 1)
        self.assertFalse(Course.objects.filter(slug='catalog-course').exists())
        self.assertFalse(LearningPath.objects.filter(slug='catalog-path').exists())
        self.assertFalse(BusinessListing.objects.exists())
        self.assertEqual(list(User.all_companies.order_by('pk').values()), self.original_users)

    def test_invalid_child_rolls_back_previously_created_parents(self):
        incoming = bundle()
        incoming['payload']['tables'][4]['rows'][0]['fields']['module_type'] = 'quiz'
        incoming['payload_sha256'] = transfer.digest(incoming['payload'])
        with self.assertRaises(ValidationError):
            transfer.import_catalog(incoming, apply=True)
        self.assertFalse(Course.objects.filter(slug='catalog-course').exists())
        self.assertFalse(LearningPath.objects.filter(slug='catalog-path').exists())

    def test_auth_models_and_owner_fields_are_rejected(self):
        incoming = bundle()
        incoming['payload']['tables'].append({'model': 'accounts.user', 'rows': []})
        incoming['payload_sha256'] = transfer.digest(incoming['payload'])
        with self.assertRaises(ValueError):
            transfer.import_catalog(incoming, apply=True)
        incoming = bundle()
        incoming['payload']['tables'][-1]['rows'][0]['fields']['company'] = self.owner.company_id
        incoming['payload_sha256'] = transfer.digest(incoming['payload'])
        with self.assertRaises(ValueError):
            transfer.import_catalog(incoming, apply=True)
        self.assertEqual(list(User.all_companies.order_by('pk').values()), self.original_users)

    def test_missing_foreign_key_is_not_bound_to_matching_production_id(self):
        incoming = bundle()
        incoming['payload']['tables'][3]['rows'][0]['fields']['path'] = self.existing_path.pk
        incoming['payload_sha256'] = transfer.digest(incoming['payload'])
        with self.assertRaisesRegex(ValueError, 'Missing catalogue parent'):
            transfer.import_catalog(incoming, apply=True)
        self.assertFalse(Course.objects.filter(slug='catalog-course').exists())

    def test_empty_json_default_is_valid_catalogue_content(self):
        incoming = bundle()
        table = next(t for t in incoming['payload']['tables'] if t['model'] == 'ai.compliancerule')
        table['rows'] = [source_row('ai.compliancerule', 99,
            code='catalog-public-reference', title='Public reference', jurisdiction='ZA',
            summary='Reference guidance.', source_url='https://www.gov.za/',
            source_checked_on='2026-11-24', review_due_on='2027-11-24',
            effective_from='2026-01-01', version='1', parameters={})]
        incoming['payload_sha256'] = transfer.digest(incoming['payload'])
        transfer.import_catalog(incoming, apply=True)
        from apps.ai.models import ComplianceRule
        self.assertEqual(ComplianceRule.objects.get(code='catalog-public-reference').parameters, {})
