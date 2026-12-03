import time
from django.core.management.base import BaseCommand
from django.db import close_old_connections


class Command(BaseCommand):
    help = 'Retry the transactional email outbox independently of web requests.'

    def handle(self, *args, **options):
        from apps.companies.models import EmailNotification
        from apps.companies.notifications import deliver_notification
        while True:
            close_old_connections()
            ids = list(EmailNotification.all_companies.filter(company__is_active=True,
                status__in=['pending', 'failed'], attempts__lt=3).order_by('created_at').values_list('pk', flat=True)[:100])
            for pk in ids:
                deliver_notification(pk)
            time.sleep(30)
