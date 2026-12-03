from pathlib import Path
from django.core.management.base import BaseCommand
from django.conf import settings
from functionalities.find_smes.directory import import_seed


class Command(BaseCommand):
    help='Idempotently preload the supplied SME Explorer directory into database rows.'

    def add_arguments(self,parser):
        parser.add_argument('--file',default=str(Path(settings.BASE_DIR)/'apps/find_smes/data/sa_smes_w_address.csv'))

    def handle(self,*args,**options):
        self.stdout.write(str(import_seed(options['file'])))
