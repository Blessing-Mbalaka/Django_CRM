from unittest.mock import patch
from unittest import skipUnless
from importlib.util import find_spec
from django.core.files.base import ContentFile
from django.test import SimpleTestCase, override_settings
from apps.companies.tenancy import company_context
from types import SimpleNamespace
from django.http import Http404
from apps.companies.storage import company_media


@skipUnless(find_spec('storages') and find_spec('boto3'), 'Install requirements-production.txt for Garage tests.')
class GarageStorageTests(SimpleTestCase):
    def test_private_ai_prefix_cannot_use_legacy_original_company_media_access(self):
        request = SimpleNamespace(user=SimpleNamespace(is_authenticated=True), company=SimpleNamespace(pk=1,is_original=True))
        with self.assertRaises(Http404):
            company_media(request, '_private/ai/7/book.pdf')

    def storage(self, private=False):
        from apps.companies.s3_storage import CompanyS3Storage, PrivateS3Storage
        cls = PrivateS3Storage if private else CompanyS3Storage
        return cls(access_key='test-key',secret_key='test-secret',bucket_name='private-test',region_name='garage',endpoint_url='http://127.0.0.1:3900')

    @override_settings(MEDIA_URL='/media/')
    def test_storage_urls_stay_on_authorised_app_routes(self):
        self.assertEqual(self.storage().url('companies/7/a b.pdf'), '/media/companies/7/a%20b.pdf')
        with self.assertRaises(ValueError):
            self.storage(private=True).url('7/book.pdf')

    def test_tenant_prefix_is_added_once(self):
        from storages.backends.s3 import S3Storage
        with company_context(7), patch.object(S3Storage,'save',return_value='saved') as save:
            self.storage().save('documents/a.pdf',ContentFile(b'test'))
            self.assertEqual(save.call_args.args[0], 'companies/7/documents/a.pdf')
            self.storage().save('companies/7/documents/a.pdf',ContentFile(b'test'))
            self.assertEqual(save.call_args.args[0], 'companies/7/documents/a.pdf')
