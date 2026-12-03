from django.core.management.base import BaseCommand
from functionalities.ai.compliance import seed_rules


class Command(BaseCommand):
    help = 'Install the reviewed, versioned South African public compliance reference catalogue.'

    def handle(self, *args, **options):
        seed_rules()
        self.stdout.write(self.style.SUCCESS('Six official-source compliance screening rules installed (reviewed 2026-11-24).'))
