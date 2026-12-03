from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from apps.accounts.models import User
from apps.ai.models import AIConfiguration, KnowledgeDomain
from apps.companies.models import Company
from apps.companies.tenancy import company_context


class Command(BaseCommand):
    help = 'Prepare verified synthetic SME bot accounts and the local Ollama provider.'

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError('Synthetic testing setup is development-only.')
        call_command('seed_sme_bot')
        for company in Company.objects.filter(slug__in=['sme-bot-alpha', 'sme-bot-beta']):
            with company_context(company):
                for user in User.objects.filter(company=company, username__in=['bot.admin', 'bot.manager', 'bot.staff']):
                    user.is_active = True
                    user.invitation_pending = False
                    user.verified_email = user.email.strip()
                    user.email_verified_at = timezone.now()
                    user.save(update_fields=['is_active', 'invitation_pending', 'verified_email', 'email_verified_at'])
                AIConfiguration.objects.update_or_create(company=company, defaults={'provider': 'ollama', 'model': 'tinyllama:latest'})
                for name in ['Finance', 'Operations', 'Marketing', 'Strategy', 'Compliance', 'Human Resources']:
                    KnowledgeDomain.objects.get_or_create(company=company, name=name)
        self.stdout.write(self.style.SUCCESS('Synthetic accounts verified and active. Ollama default: tinyllama:latest.'))
