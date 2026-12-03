from datetime import timedelta
from uuid import uuid4
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.utils import timezone
from apps.companies.models import Company
from apps.companies.notifications import EVENTS, date_label, queue_notification


class Command(BaseCommand):
    help = 'Send eight explicitly labelled sample transactional emails to one test recipient; no live business actions are performed.'

    def add_arguments(self,parser):
        parser.add_argument('--company',required=True)
        parser.add_argument('--to',required=True)

    def handle(self,*args,**options):
        if settings.EMAIL_BACKEND != 'django.core.mail.backends.smtp.EmailBackend' or not settings.EMAIL_HOST or not settings.TRANSACTIONAL_EMAILS_ENABLED:
            raise CommandError('Configure SMTP and enable TRANSACTIONAL_EMAILS_ENABLED first.')
        try:
            validate_email(options['to'])
        except ValidationError as exc:
            raise CommandError('Enter a valid test recipient.') from exc
        company = Company.objects.filter(slug=options['company'],is_active=True).first()
        if not company:
            raise CommandError('Choose an active company code.')
        samples = {
            'business_registered':[('Company',company.name),('Company code',company.slug),('Username','sample-owner'),('Access','Business administrator')],
            'mentor_approved':[('Expertise','Business growth and cash flow'),('Directory visibility','Visible'),('Company code',company.slug)],
            'event_confirmed':[('Event','Sample business growth workshop'),('When',date_label(timezone.now()+timedelta(days=7))),('Venue','Sample online workshop'),('Company code',company.slug)],
            'event_cancelled':[('Event','Sample business growth workshop'),('When',date_label(timezone.now()+timedelta(days=7))),('Company code',company.slug)],
        }
        batch = uuid4()
        failures = []
        for kind in EVENTS:
            if kind in ('email_verification', 'employee_invitation', 'invoice_sent'):
                continue
            details = samples.get(kind,[('Learner','Sample learner'),('Mentor','Sample approved mentor'),('Scheduled time',date_label(timezone.now()+timedelta(days=5))),('Topic','Sample cash-flow planning session'),('Status',kind.removeprefix('booking_').title())])
            notification = queue_notification(company=company,recipient=options['to'],kind=kind,data={'name':'Test recipient','details':details},event_key=f'test:{batch}:{kind}',test=True)
            if notification:
                notification.refresh_from_db()
            if not notification or notification.status != 'sent':
                failures.append(kind)
                self.stdout.write(f'{kind}: not accepted; retained for inspection')
            else:
                self.stdout.write(f'{kind}: SMTP accepted')
        if failures:
            raise CommandError(f'{len(failures)} test message(s) were not accepted. Do not resend the whole batch; inspect failures first.')
        self.stdout.write(self.style.SUCCESS('All 8 labelled test emails accepted by SMTP. Confirm inbox receipt separately.'))
