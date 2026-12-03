import io
import tempfile
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from reportlab.pdfgen.canvas import Canvas
from apps.accounts.models import User
from apps.accounts.test_helpers import verified_user
from apps.companies.models import Company
from apps.ai.models import KnowledgeSource, AIJob
from functionalities.ai.jobs import process_one


class SourceDownloadTests(TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.fields = [KnowledgeSource._meta.get_field('original_file'), AIJob._meta.get_field('upload')]
        self.storages = [field.storage for field in self.fields]
        for field in self.fields:
            field.storage = FileSystemStorage(location=self.directory.name)
        company = Company.objects.create(name='Download company',slug='download-company')
        self.user = verified_user(User.objects,company=company,username='owner',role='admin')
        self.client.force_login(self.user)
        buffer = io.BytesIO()
        pdf = Canvas(buffer)
        pdf.drawString(50,750,'Business invoice policy: reconcile payments every Friday.')
        pdf.save()
        self.pdf = buffer.getvalue()

    def tearDown(self):
        for field,storage in zip(self.fields,self.storages):
            field.storage = storage
        self.directory.cleanup()

    def upload(self, background=False):
        return self.client.post('/api/v1/ai/studio/sources/upload/',{'file':SimpleUploadedFile('policy.pdf',self.pdf,content_type='application/pdf'),
            'title':'Invoice policy','kind':'procedure','license':'Synthetic test','rights_confirmed':'true','background':str(background).lower()})

    def test_original_pdf_downloads_as_attachment_without_public_storage_path(self):
        uploaded = self.upload()
        self.assertEqual(uploaded.status_code,201,uploaded.content)
        self.assertNotIn('ai-uploads',uploaded.content.decode())
        response = self.client.get(uploaded.json()['download_url'])
        self.assertEqual(response.status_code,200)
        self.assertIn('attachment',response['Content-Disposition'])
        self.assertIn('policy.pdf',response['Content-Disposition'])
        self.assertEqual(b''.join(response.streaming_content),self.pdf)
        self.assertEqual(response['X-Content-Type-Options'],'nosniff')

    def test_background_ingestion_preserves_original_and_releases_queue_reference(self):
        uploaded = self.upload(True)
        self.assertEqual(uploaded.status_code,202,uploaded.content)
        process_one()
        job = AIJob.all_companies.get(pk=uploaded.json()['job_id'])
        self.assertEqual(job.status,'completed',job.error)
        self.assertFalse(job.upload)
        source = KnowledgeSource.all_companies.get(pk=job.result['source_id'])
        self.assertTrue(source.original_file.storage.exists(source.original_file.name))
        response = self.client.get(f'/api/v1/ai/studio/sources/{source.pk}/download/')
        self.assertEqual(b''.join(response.streaming_content),self.pdf)

    def test_other_company_cannot_download_original(self):
        uploaded = self.upload()
        company = Company.objects.create(name='Other download company',slug='other-download-company')
        other = verified_user(User.objects,company=company,username='owner',role='admin')
        self.client.force_login(other)
        self.assertEqual(self.client.get(uploaded.json()['download_url']).status_code,404)

    def test_anonymous_download_is_denied(self):
        uploaded = self.upload()
        self.client.logout()
        self.assertIn(self.client.get(uploaded.json()['download_url']).status_code,[401,403])
