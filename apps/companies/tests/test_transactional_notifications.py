from apps.accounts.test_helpers import verified_user
from datetime import timedelta
from unittest.mock import patch
from django.core import mail
from django.db import transaction
from django.test import TestCase, Client, override_settings
from django.utils import timezone
from apps.accounts.models import User
from apps.academy.models import MentorProfile, MentorAvailability, MentorshipBooking, AcademyEvent
from apps.companies.models import Company, EmailNotification
from apps.companies.notifications import queue_notification, deliver_notification, EVENTS, render_notification
from apps.companies.tenancy import company_context


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',TESTING_NOTIFICATIONS=True,
                   TRANSACTIONAL_EMAILS_ENABLED=True,DEFAULT_FROM_EMAIL='System <system@example.test>')
class TransactionalNotificationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = Company.objects.create(name='Mail Alpha',slug='mail-alpha')
        cls.b = Company.objects.create(name='Mentor Bravo',slug='mail-bravo')
        with company_context(cls.a):
            cls.learner = verified_user(User.objects,username='learner',password='Mail-Test-984!',email='learner@example.test')
        with company_context(cls.b):
            cls.mentor_user = verified_user(User.objects,username='mentor',password='Mail-Test-984!',email='mentor@example.test')
        cls.mentor = MentorProfile.objects.create(user=cls.mentor_user,expertise='Finance',is_approved=True,is_active=True)
        starts=timezone.now()+timedelta(days=2)
        cls.slot=MentorAvailability.objects.create(mentor=cls.mentor,starts_at=starts,ends_at=starts+timedelta(hours=1))
        cls.event = AcademyEvent.objects.create(company=cls.a,slug='mail-event',title='Growth Workshop',starts_at=timezone.now()+timedelta(days=7),is_published=True)

    def as_user(self,user):
        client = Client()
        client.force_login(user)
        return client

    def post(self,client,url,data=None):
        return client.post(url,data or {},content_type='application/json')

    def test_registration_sends_branded_welcome_without_password(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post('/accounts/register/',{'company_name':'New Mail Business','company_code':'new-mail-business','username':'owner','email':'owner@example.test','password1':'Welcome-Strong-993!','password2':'Welcome-Strong-993!'})
        self.assertEqual(response.status_code,302,response.content)
        self.assertEqual(len(mail.outbox),1)
        email = mail.outbox[0]
        self.assertIn('New Mail Business',email.subject)
        self.assertIn('owner@example.test',email.body)
        self.assertNotIn('Company code', email.body)
        self.assertNotIn('Welcome-Strong-993!',email.body)
        self.assertIn('text/html',email.alternatives[0].mimetype)

    def test_mentor_approval_notifies_once_and_reports_actual_visibility(self):
        self.mentor.is_approved = False
        self.mentor.is_active = False
        self.mentor.save()
        with self.captureOnCommitCallbacks(execute=True):
            self.mentor.is_approved = True
            self.mentor.save(update_fields=['is_approved'])
            self.mentor.save(update_fields=['is_approved'])
        self.assertEqual(len(mail.outbox),1)
        self.assertIn('Mentor Bravo',mail.outbox[0].subject)
        self.assertIn('Hidden until made visible',mail.outbox[0].body)
        self.assertEqual(mail.outbox[0].to,['mentor@example.test'])

    def test_booking_request_accept_and_cancel_email_only_both_participants(self):
        learner, mentor = self.as_user(self.learner),self.as_user(self.mentor_user)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.post(learner,'/api/v1/academy/mentorship-bookings/',{'mentor':self.mentor.pk,'topic':'Private finance question','slot':self.slot.pk})
        self.assertEqual(response.status_code,201,response.content)
        booking_id = response.json()['id']
        self.assertEqual(len(mail.outbox),2)
        self.assertTrue(all('Session ends' in e.body for e in mail.outbox))
        self.assertEqual({e.to[0] for e in mail.outbox},{'learner@example.test','mentor@example.test'})
        self.assertTrue(all('Mail Alpha' in e.subject for e in mail.outbox))
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.post(mentor,f'/api/v1/academy/mentorship-bookings/{booking_id}/accept/').status_code,200)
            self.assertEqual(self.post(learner,f'/api/v1/academy/mentorship-bookings/{booking_id}/cancel/').status_code,200)
        self.assertEqual(len(mail.outbox),6)
        self.assertTrue(all(e.to in (['learner@example.test'],['mentor@example.test']) for e in mail.outbox))
        self.assertEqual(set(EmailNotification.all_companies.values_list('company_id',flat=True)),{self.a.pk})

    def test_declined_booking_notifies_without_changing_other_company_data(self):
        learner,mentor = self.as_user(self.learner),self.as_user(self.mentor_user)
        response = self.post(learner,'/api/v1/academy/mentorship-bookings/',{'mentor':self.mentor.pk,'topic':'Question','slot':self.slot.pk})
        with self.captureOnCommitCallbacks(execute=True):
            declined = self.post(mentor,f"/api/v1/academy/mentorship-bookings/{response.json()['id']}/decline/")
        self.assertEqual(declined.status_code,200)
        self.assertEqual(len(mail.outbox),2)
        self.assertTrue(all('declined' in e.subject for e in mail.outbox))

    def test_event_registration_and_cancel_are_idempotent_for_email(self):
        client = self.as_user(self.learner)
        register = f'/api/v1/academy/events/{self.event.slug}/register/'
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.post(client,register).status_code,201)
            self.assertEqual(self.post(client,register).status_code,200)
        self.assertEqual(len(mail.outbox),1)
        self.assertIn('Growth Workshop',mail.outbox[0].body)
        self.assertIn('SAST',mail.outbox[0].body)
        with self.captureOnCommitCallbacks(execute=True):
            self.post(client,register.replace('/register/','/unregister/'))
            self.post(client,register.replace('/register/','/unregister/'))
        self.assertEqual(len(mail.outbox),2)
        self.assertTrue(all(e.to==['learner@example.test'] for e in mail.outbox))

    def test_rollback_sends_nothing_and_removes_pending_email(self):
        with self.captureOnCommitCallbacks(execute=True):
            try:
                with transaction.atomic():
                    queue_notification(company=self.a,recipient='learner@example.test',kind='business_registered',data={},event_key='rolled-back')
                    raise ValueError('abort')
            except ValueError:
                pass
        self.assertEqual(len(mail.outbox),0)
        self.assertFalse(EmailNotification.all_companies.exists())

    def test_smtp_failure_preserves_action_and_allows_safe_retry(self):
        with patch('apps.companies.notifications.send_company_email',side_effect=RuntimeError('PRIVATE-PASSWORD')):
            with self.captureOnCommitCallbacks(execute=True):
                self.post(self.as_user(self.learner),f'/api/v1/academy/events/{self.event.slug}/register/')
        notification = EmailNotification.all_companies.get()
        self.assertEqual(notification.status,'failed')
        self.assertNotIn('PRIVATE',notification.last_error)
        self.assertTrue(self.event.registrations.filter(user=self.learner).exists())
        self.assertTrue(deliver_notification(notification.pk))
        self.assertFalse(deliver_notification(notification.pk))
        self.assertEqual(len(mail.outbox),1)

    def test_render_escapes_user_content_and_all_test_variants_are_labelled(self):
        for kind in EVENTS:
            subject,text,html = render_notification(self.a,kind,{'name':'<script>bad</script>','details':[('Topic','<img onerror=bad>')]},test=True)
            self.assertTrue(subject.startswith('[TEST]'))
            self.assertIn('TEST EMAIL',html)
            self.assertNotIn('<script>',html)
            self.assertNotIn('<img onerror',html)

    @override_settings(TRANSACTIONAL_EMAILS_ENABLED=False)
    def test_disabled_notifications_do_not_queue_or_send(self):
        with self.captureOnCommitCallbacks(execute=True):
            result = queue_notification(company=self.a,recipient='learner@example.test',kind='business_registered',data={},event_key='off')
        self.assertIsNone(result)
        self.assertFalse(EmailNotification.all_companies.exists())

    def test_deactivated_company_pending_mail_is_not_sent(self):
        notification = queue_notification(company=self.a,recipient='learner@example.test',kind='business_registered',data={},event_key='inactive')
        self.a.is_active = False
        self.a.save()
        self.assertFalse(deliver_notification(notification.pk))
        self.assertEqual(len(mail.outbox),0)
