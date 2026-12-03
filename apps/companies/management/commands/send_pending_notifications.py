from django.core.management.base import BaseCommand, CommandError
from apps.companies.models import Company, EmailNotification
from apps.companies.notifications import deliver_notification


class Command(BaseCommand):
    help = 'Deliver pending/failed transactional emails for one active company (maximum three attempts each).'

    def add_arguments(self,parser):
        parser.add_argument('--company',required=True)
        parser.add_argument('--limit',type=int,default=50)

    def handle(self,*args,**options):
        company = Company.objects.filter(slug=options['company'],is_active=True).first()
        if not company or not 1 <= options['limit'] <= 500:
            raise CommandError('Choose an active company and a limit between 1 and 500.')
        ids = list(EmailNotification.all_companies.filter(company=company,status__in=['pending','failed'],attempts__lt=3).order_by('created_at').values_list('pk',flat=True)[:options['limit']])
        sent = sum(deliver_notification(pk) for pk in ids)
        self.stdout.write(f'{sent} of {len(ids)} notifications accepted by SMTP. Inspect pending/failed records before retrying again.')
