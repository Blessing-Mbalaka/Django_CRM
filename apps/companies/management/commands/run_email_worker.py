import time
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.db.models import Case, When, Value, IntegerField


class Command(BaseCommand):
    help = 'Retry the transactional email outbox independently of web requests.'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true', help='Process one batch, then exit.')

    def handle(self, *args, **options):
        from apps.companies.models import EmailNotification
        from apps.companies.notifications import deliver_notification
        while True:
            close_old_connections()
            ids = list(EmailNotification.all_companies.filter(company__is_active=True,
                status__in=['pending', 'failed'], attempts__lt=3).annotate(
                    delivery_priority=Case(When(kind__in=['password_reset','email_verification','employee_invitation','mentor_invitation'], then=Value(0)), default=Value(1), output_field=IntegerField())
                ).order_by('delivery_priority','created_at').values_list('pk', flat=True)[:100])
            for pk in ids:
                deliver_notification(pk)
            if options['once']:
                return
            time.sleep(settings.EMAIL_WORKER_POLL_SECONDS)
