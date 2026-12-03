from django.core.management.base import BaseCommand, CommandError
from apps.academy.funding_sources import SOURCES, sync_source


class Command(BaseCommand):
    help = 'Import public funding/tender feeds. Safe to repeat; records are deduplicated by publisher and identifier.'

    def add_arguments(self, parser):
        parser.add_argument('--source', choices=['all', *SOURCES], default='all')
        parser.add_argument('--pages', type=int, default=1)
        parser.add_argument('--page-size', type=int, default=25)
        parser.add_argument('--days', type=int, default=30)

    def handle(self, *args, **options):
        keys = list(SOURCES) if options['source'] == 'all' else [options['source']]
        failed = []
        for key in keys:
            try:
                run = sync_source(key, pages=options['pages'], page_size=options['page_size'], days=options['days'])
            except ValueError as exc:
                raise CommandError(str(exc)) from exc
            self.stdout.write(f'{key}: {run.status}; {run.message}')
            self.stdout.flush()
            if run.status != 'success':
                failed.append(key)
        if failed:
            raise CommandError('Some sources could not be fully imported: '+', '.join(failed)+'. See the source history; successful imports were retained.')
