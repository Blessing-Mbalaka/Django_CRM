from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Explicitly download and cache the small CPU embedding model before using it in the worker.'

    def add_arguments(self, parser):
        parser.add_argument('--company', default='', help='Optionally embed existing readable chunks for this company code only.')

    def handle(self, *args, **options):
        from functionalities.ai.embeddings import SMALL_MODEL
        try:
            from sentence_transformers import SentenceTransformer
            model = SentenceTransformer(SMALL_MODEL, device='cpu', trust_remote_code=False)
            vector = model.encode(['Business process test'], normalize_embeddings=True)
            self.stdout.write(f'Cached {SMALL_MODEL}; embedding dimensions: {len(vector[0])}.')
            if options['company']:
                from apps.companies.models import Company
                from apps.ai.models import KnowledgeChunk
                from itertools import islice
                company = Company.objects.filter(slug=options['company']).first()
                if not company:
                    raise CommandError('Company code not found.')
                chunks = iter(KnowledgeChunk.all_companies.filter(company_id=company.pk,
                    source__company_id=company.pk, source__status__in=['pending', 'verified']).order_by('pk').iterator(chunk_size=16))
                count = 0
                model.max_seq_length = 256
                while True:
                    batch = list(islice(chunks, 8))
                    if not batch:
                        break
                    vectors = model.encode([item.text for item in batch], batch_size=8, normalize_embeddings=True, show_progress_bar=False).tolist()
                    for chunk, embedding in zip(batch, vectors):
                        KnowledgeChunk.all_companies.filter(pk=chunk.pk, company_id=company.pk).update(embedding=embedding, embedding_model=SMALL_MODEL)
                    count += len(batch)
                self.stdout.write(f'Embedded {count} chunks for {company.slug}; review status unchanged.')
        except (ImportError, OSError, RuntimeError, MemoryError, ValueError):
            raise CommandError('Cannot prepare embeddings. Install requirements-rag.txt and check network/RAM. BM25 remains available.')
