"""Transactional, company-branded notifications, delivered only after commit."""
from functools import partial
from zoneinfo import ZoneInfo
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone
from .emailing import send_company_email
from .models import EmailNotification
from .tenancy import company_context

EVENTS = {
    'mentor_matching': ('Mentorship status update', 'Your mentorship approach has been updated. Review the status below.'),
    'mentor_invitation': ('You are invited to join the mentor network', 'Accept or reject this invitation below. If you accept, you can create your mentor account and complete your profile.'),
    'invoice_sent': ('Your invoice is attached', 'Please find your invoice attached as a PDF. Payment information, line items and the outstanding balance are included in the attachment.'),
    'employee_invitation': ('You are invited to join your company workspace', 'Your company administrator has invited you to join the workspace. Accept this invitation to confirm your email address and choose your own password. Your administrator has selected the role shown below.'),
    'email_verification': ('Verify your email address', 'Please verify your email address before accessing the apps. If you did not register this account, ignore this email.'),
    'business_registered': ('Your business workspace is ready', 'Your business has been registered successfully. You can sign in and start using your workspace.'),
    'mentor_approved': ('Your mentor application has been approved', 'Your mentor application has been approved. Directory visibility is shown below; approval alone does not make a hidden profile visible.'),
    'booking_requested': ('Mentorship booking requested', 'A mentorship request has been saved. It is awaiting the assigned mentor’s response.'),
    'booking_accepted': ('Mentorship booking accepted', 'The assigned mentor has accepted this booking. Your private conversation is now available in the workspace.'),
    'booking_declined': ('Mentorship booking declined', 'The assigned mentor has declined this booking. The learner can request a different mentor or time.'),
    'booking_cancelled': ('Mentorship booking cancelled', 'The learner has cancelled this booking. No further messages can be sent for this booking; existing conversation history is retained.'),
    'event_confirmed': ('Your event registration is confirmed', 'Your event registration has been saved for your signed-in account.'),
    'event_cancelled': ('Your event registration has been cancelled', 'Your event registration has been cancelled. If places remain available, you can register again.'),
}


def date_label(value):
    return timezone.localtime(value,ZoneInfo('Africa/Johannesburg')).strftime('%d %B %Y at %H:%M SAST') if value else 'Time to be arranged'


def render_notification(company, kind, data, *, test=False):
    title, message = EVENTS[kind]
    subject = f"{'[TEST] ' if test else ''}{company.name} — {title}"
    origin = settings.PUBLIC_APP_URL.rstrip('/')
    route = 'mentorship' if kind.startswith('booking_') or kind == 'mentor_approved' else ('events' if kind.startswith('event_') else 'dashboard')
    action_url = data.get('action_url') or (f'{origin}/academy/#{route}' if origin else '')
    if data.get('no_action'): action_url = ''
    context = {'secondary_url': data.get('secondary_url', ''), 'secondary_label': data.get('secondary_label', ''), 'company':company,'title':title,'message':message,'name':data.get('name','there'),
               'details':data.get('details',[]),'test':test,'action_url':action_url,'action_label':data.get('action_label','Open your workspace')}
    return subject, render_to_string('companies/emails/notification.txt',context), render_to_string('companies/emails/notification.html',context)


def queue_notification(*, company, recipient, kind, data, event_key, test=False, expires_at=None, attachment_name='', attachment_content=None):
    if not settings.TRANSACTIONAL_EMAILS_ENABLED or not company.is_active or not recipient:
        return None
    try:
        validate_email(recipient)
    except ValidationError:
        return None
    subject, text, html = render_notification(company,kind,data,test=test)
    with company_context(company):
        notification, created = EmailNotification.objects.get_or_create(event_key=event_key,
            defaults={'company':company,'kind':kind,'recipient':recipient,'subject':subject,'text_body':text,'html_body':html,'expires_at':expires_at,'attachment_name':attachment_name,'attachment_content':attachment_content})
    if created and not getattr(settings, 'EMAIL_DELIVERY_ASYNC', False):
        transaction.on_commit(partial(deliver_notification,notification.pk))
    return notification


def deliver_notification(pk):
    # Claim before network I/O; duplicate callbacks/workers cannot send together.
    with transaction.atomic():
        notification = EmailNotification.all_companies.select_for_update().select_related('company').get(pk=pk)
        if notification.status not in ('pending','failed') or notification.attempts >= 3:
            return False
        if notification.expires_at and notification.expires_at <= timezone.now():
            EmailNotification.all_companies.filter(pk=pk).update(status='cancelled',last_error='Expired email link; request a fresh verification email.')
            return False
        if not notification.company.is_active or not settings.TRANSACTIONAL_EMAILS_ENABLED:
            return False
        if ((settings.EMAIL_BACKEND != 'django.core.mail.backends.smtp.EmailBackend' or not settings.EMAIL_HOST)
                and not getattr(settings,'TESTING_NOTIFICATIONS',False)):
            # Console output is not email delivery. Retain pending until configured.
            return False
        claimed = EmailNotification.all_companies.filter(pk=pk,status=notification.status).update(status='processing',attempts=notification.attempts+1,last_error='')
        if not claimed:
            return False
    try:
        attachment_options = {}
        if notification.kind == 'password_reset':
            attachment_options['wrap_html'] = False
        if notification.attachment_content:
            attachment_options['attachments']=[(notification.attachment_name,bytes(notification.attachment_content),'application/pdf')]
        _, accepted = send_company_email(company=notification.company,recipient=notification.recipient,
            subject=notification.subject,body=notification.text_body,html_body=notification.html_body,**attachment_options)
        if accepted != 1:
            raise RuntimeError('SMTP did not accept the message')
    except Exception:
        # Never expose SMTP credentials/server responses or roll back user work.
        EmailNotification.all_companies.filter(pk=pk).update(status='failed',last_error='Email could not be sent. Check system SMTP and retry.')
        return False
    changes = {'status':'sent','sent_at':timezone.now(),'last_error':''}
    if notification.kind in ('email_verification', 'employee_invitation', 'password_reset'):
        changes.update(text_body='Verification link removed after SMTP acceptance.',html_body='Verification link removed after SMTP acceptance.')
    EmailNotification.all_companies.filter(pk=pk).update(**changes)
    return True


def welcome_business(company, owner):
    return queue_notification(company=company,recipient=owner.email,kind='business_registered',
        data={'name':owner.get_full_name() or owner.username,'details':[('Company',company.name),('Sign-in email',owner.email),('Access','Business administrator')]},event_key=f'business:{company.pk}:registered:{owner.pk}')


def mentor_approved(mentor):
    from uuid import uuid4
    if mentor.user.is_active and mentor.user.company.is_active:
        return queue_notification(company=mentor.user.company,recipient=mentor.user.email,kind='mentor_approved',
            data={'name':mentor.user.get_full_name() or mentor.user.username,'action_url':settings.PUBLIC_APP_URL.rstrip('/')+'/accounts/mentors/login/','action_label':'Mentor sign in','details':[('Expertise',mentor.expertise),('Directory visibility','Visible' if mentor.is_active else 'Hidden until made visible'),('Mentor email',mentor.user.email),('Sign-in','Use mentor sign-in with your email and password')]},event_key=f'mentor:{mentor.pk}:approved:{uuid4()}')


def booking_updated(booking):
    kind = 'booking_'+booking.status
    if kind not in EVENTS:
        return
    details = [('Learner',booking.learner.get_full_name() or booking.learner.username),
               ('Mentor',booking.mentor.user.get_full_name() or booking.mentor.user.username),
               ('Scheduled time',date_label(booking.requested_for)),('Topic',booking.topic),('Status',booking.get_status_display())]
    if booking.slot_id:
        details.insert(3, ('Session ends', date_label(booking.slot.ends_at)))
    for role, user in [('learner',booking.learner),('mentor',booking.mentor.user)]:
        if user.is_active and user.company.is_active:
            queue_notification(company=booking.company,recipient=user.email,kind=kind,
                data={'name':user.get_full_name() or user.username,'details':[('Your role',role.title())]+details},
                event_key=f'booking:{booking.pk}:{booking.status}:{role}')


def event_updated(registration, *, cancelled=False):
    kind = 'event_cancelled' if cancelled else 'event_confirmed'
    user, event = registration.user, registration.event
    if user.is_active and user.company.is_active:
        return queue_notification(company=registration.company,recipient=user.email,kind=kind,
            data={'name':user.get_full_name() or user.username,'details':[('Event',event.title),('When',date_label(event.starts_at)),('Venue',event.venue or 'See the event page'),('Company',registration.company.name)]},
            event_key=f'event-registration:{registration.pk}:{kind}')
