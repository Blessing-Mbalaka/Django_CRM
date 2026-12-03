import io
import uuid
from django.test import TestCase
from django.core.files.uploadedfile import SimpleUploadedFile
from apps.accounts.models import User
from apps.accounts.test_helpers import verified_user
from apps.companies.models import Company
from apps.ai.models import Agent, KnowledgeSource, KnowledgeChunk, AgentSource, AIConfiguration
from functionalities.ai.large_ingestion import MAX_UPLOAD, iter_extract, ingest_source
from functionalities.ai.knowledge import retrieve_sources
from functionalities.ai.search_policy import query_plan
from functionalities.ai.studio import execute


class LargeLibraryTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(name='Large library', slug='large-library')
        self.user = verified_user(User.objects, company=self.company, username='owner', role='admin')
        self.agent = Agent.objects.create(company=self.company, name='Finance advisor', function='finance', objective='Review financial guidance.', tools=['knowledge'])
        AIConfiguration.objects.create(company=self.company, provider='local')

    def test_limit_is_300_mib_and_rejects_larger_files(self):
        self.assertEqual(MAX_UPLOAD, 300 * 1024 * 1024)
        upload = SimpleUploadedFile('book.txt', b'Business finance')
        upload.size = MAX_UPLOAD + 1
        with self.assertRaises(ValueError):
            list(iter_extract(upload))

    def test_pdf_beyond_old_500_page_cap_is_processed(self):
        from pypdf import PdfWriter
        writer = PdfWriter()
        for index in range(501):
            writer.add_blank_page(width=100, height=100)
        stream = io.BytesIO()
        writer.write(stream)
        pages = list(iter_extract(SimpleUploadedFile('long-book.pdf', stream.getvalue())))
        self.assertEqual(len(pages), 501)
        self.assertEqual(pages[-1][0], 'page 501')

    def test_large_text_is_split_without_losing_tail(self):
        data = ('Financial controls and invoice collections. ' * 60000 + 'TAILMARKER').encode()
        sections = list(iter_extract(SimpleUploadedFile('book.txt', data)))
        self.assertGreater(len(sections), 1)
        self.assertEqual(''.join(text for _, text in sections), data.decode())

    def test_chunking_preserves_end_and_cross_page_context(self):
        source = ingest_source(self.user, {'title': 'Book', 'kind': 'procedure', 'license': 'Test permission', 'rights_confirmed': True},
            [('page 1', 'Invoice collection ' * 300), ('page 2', 'Revenue guidance TAILMARKER')])
        self.assertEqual(source.status, 'pending')
        self.assertIn('TAILMARKER', source.chunks.last().text)
        self.assertIn('collection', source.chunks.last().text)
        self.assertEqual(source.cleaning_report['chunks'], source.chunks.count())

    def test_search_includes_chunks_after_old_10000_limit(self):
        source = KnowledgeSource.objects.create(company=self.company, title='Full book', kind='textbook', license='Test', rights_confirmed=True,
            uploaded_by=self.user, status='verified', cleaned_text='', checksum='test')
        KnowledgeChunk.all_companies.bulk_create([KnowledgeChunk(company=self.company, source=source, position=index, locator=str(index),
            text='Ordinary business discussion' if index < 10000 else 'uniqueinvoicecollectiontail') for index in range(10001)], batch_size=500)
        AgentSource.objects.create(company=self.company, agent=self.agent, source=source)
        result = retrieve_sources(self.agent, 'uniqueinvoicecollectiontail', user=self.user)
        self.assertEqual(result[0]['locator'], '10000')

    def test_greeting_and_out_of_scope_do_not_call_model(self):
        AIConfiguration.objects.filter(company=self.company).update(provider='ollama')
        greeting = execute(self.user, agent=self.agent, question='Hi!', request_key=uuid.uuid4())
        self.assertEqual(greeting.status, 'completed')
        self.assertEqual(greeting.result['steps'][0]['completion']['provider'], 'scope_router')
        unrelated = execute(self.user, agent=self.agent, question='Who won the football world cup?', request_key=uuid.uuid4())
        self.assertIn('Please ask a question pertaining', unrelated.result['steps'][0]['completion']['answer'])
        self.assertEqual(unrelated.result['steps'][0]['tools'], {})

    def test_optimisation_toggle_preserves_original_and_expands_synonyms(self):
        off = query_plan('How do I collect money owed?', self.agent, False)
        on = query_plan('How do I collect money owed?', self.agent, True)
        self.assertEqual(off['search_query'], 'How do I collect money owed?')
        self.assertIn('receivables', on['search_query'])
        self.assertEqual(on['original'], off['original'])

    def test_disk_upload_is_queued_and_processed_without_base64(self):
        import tempfile
        from django.core.files.storage import FileSystemStorage
        from apps.ai.models import AIJob
        from functionalities.ai.jobs import process_one
        field = AIJob._meta.get_field('upload')
        old_storage = field.storage
        with tempfile.TemporaryDirectory() as directory:
            field.storage = FileSystemStorage(location=directory)
            try:
                self.client.force_login(self.user)
                response = self.client.post('/api/v1/ai/studio/sources/upload/', {'background': 'true', 'title': 'Disk book', 'kind': 'procedure', 'license': 'Test', 'rights_confirmed': 'true',
                    'file': SimpleUploadedFile('book.txt', b'Financial controls and invoice collection guidance.')})
                self.assertEqual(response.status_code, 202, response.content)
                job = AIJob.objects.get(pk=response.json()['job_id'])
                self.assertEqual(job.status, 'queued')
                self.assertTrue(job.upload)
                self.assertNotIn('data', job.payload)
                process_one()
                job.refresh_from_db()
                self.assertEqual(job.status, 'completed', job.error)
                self.assertFalse(job.upload)
            finally:
                field.storage = old_storage

    def test_no_verified_evidence_does_not_trigger_ungrounded_model_answer(self):
        AIConfiguration.objects.filter(company=self.company).update(provider='ollama')
        run = execute(self.user, agent=self.agent, question='What is our pricing strategy?', request_key=uuid.uuid4())
        self.assertEqual(run.status, 'completed')
        self.assertIn('could not find verified evidence', run.result['steps'][0]['completion']['answer'])
