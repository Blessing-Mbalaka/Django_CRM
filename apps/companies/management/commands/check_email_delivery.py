"""Read-only delivery diagnostics without recipients, tokens or credentials."""
import json
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db.models import Count
from apps.companies.models import Company, EmailNotification


class Command(BaseCommand):
    help = 'Show company email branding, queue status and recent SMTP acceptance delays. Sends no email.'

    def handle(self, *args, **options):
        recent = []
        for item in EmailNotification.all_companies.select_related('company').order_by('-created_at')[:10]:
            recent.append({'kind':item.kind, 'company':item.company.name, 'status':item.status,
                'attempts':item.attempts, 'created_at':item.created_at.isoformat(),
                'smtp_acceptance_seconds':round((item.sent_at-item.created_at).total_seconds(),2) if item.sent_at else None})
        self.stdout.write(json.dumps({
            'smtp':{'backend':settings.EMAIL_BACKEND, 'host':settings.EMAIL_HOST,
                'port':settings.EMAIL_PORT, 'tls':settings.EMAIL_USE_TLS, 'ssl':settings.EMAIL_USE_SSL,
                'credentials_present':bool(settings.EMAIL_HOST_USER and settings.EMAIL_HOST_PASSWORD)},
            'public_app_url':settings.PUBLIC_APP_URL, 'async':settings.EMAIL_DELIVERY_ASYNC,
            'poll_seconds':settings.EMAIL_WORKER_POLL_SECONDS,
            'company_branding':list(Company.objects.values('id','name','slug','is_original')),
            'outbox':list(EmailNotification.all_companies.values('status').annotate(count=Count('pk'))),
            'recent':recent,
        }, indent=2))
