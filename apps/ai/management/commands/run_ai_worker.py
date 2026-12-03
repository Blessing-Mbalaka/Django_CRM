import time
from django.core.management.base import BaseCommand
from functionalities.ai.jobs import process_one


class Command(BaseCommand):
    help = 'Process durable SME AI jobs. Run separately from the web server.'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true')

    def handle(self, *args, **options):
        self.stdout.write('SME AI queue worker started.')
        while True:
            worked = process_one()
            if options['once']:
                return
            if not worked:
                time.sleep(2)
