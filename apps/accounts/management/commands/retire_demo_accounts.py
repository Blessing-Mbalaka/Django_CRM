from django.core.management.base import BaseCommand
from apps.accounts.models import User
from apps.accounts.demo import DEFAULT_DEMO_PASSWORD


class Command(BaseCommand):
    help = 'Disable accounts still using the exposed demo password; keep business data. Preview unless --apply.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args, **options):
        count = 0
        for user in User.all_companies.filter(is_active=True).iterator():
            if user.check_password(DEFAULT_DEMO_PASSWORD):
                count += 1
                self.stdout.write(f'{user.company.slug}: {user.username}')
                if options['apply']:
                    user.is_active = False
                    user.set_unusable_password()
                    user.save(update_fields=['is_active', 'password'])
        self.stdout.write(f'{count} demo account(s). ' + ('Disabled.' if options['apply'] else 'Preview only. Use --apply to disable.'))
