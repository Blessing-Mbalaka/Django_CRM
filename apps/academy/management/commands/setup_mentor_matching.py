from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Download/cache the source mentor recommender model all-MiniLM-L6-v2.'

    def handle(self, *args, **options):
        try:
            from sentence_transformers import SentenceTransformer
            SentenceTransformer('all-MiniLM-L6-v2')
        except Exception as exc:
            raise CommandError('Could not cache the mentor model. Install requirements-rag.txt and check model download access.') from exc
        self.stdout.write(self.style.SUCCESS('Mentor matching model cached.'))
