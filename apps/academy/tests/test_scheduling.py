from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase, Client, override_settings
from django.utils import timezone
from rest_framework.authtoken.models import Token
from apps.accounts.models import User
from apps.accounts.test_helpers import verified_user
from apps.companies.models import Company, EmailNotification
from apps.companies.tenancy import company_context
from apps.academy.models import MentorProfile, MentorAvailability, MentorshipBooking, Conversation
from apps.academy.scheduling import publish_slot, withdraw_slot, free_slots


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',TESTING_NOTIFICATIONS=True)
class MentorSchedulingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a=Company.objects.create(name='Calendar Alpha',slug='calendar-alpha')
        cls.b=Company.objects.create(name='Calendar Bravo',slug='calendar-bravo')
        cls.m=Company.objects.create(name='Independent Mentor',slug='calendar-mentor')
        with company_context(cls.a):
            cls.learner=verified_user(User.objects,username='learner',password='Calendar-Test-947!')
            cls.colleague=verified_user(User.objects,username='colleague',password='Calendar-Test-947!')
        with company_context(cls.b):
            cls.other=verified_user(User.objects,username='learner',password='Calendar-Test-947!')
        with company_context(cls.m):
            cls.mentor_user=verified_user(User.objects,username='mentor',password='Calendar-Test-947!')
            cls.second_user=verified_user(User.objects,username='second',password='Calendar-Test-947!')
        cls.mentor=MentorProfile.objects.create(user=cls.mentor_user,expertise='Finance',is_approved=True,is_active=True)
        cls.second=MentorProfile.objects.create(user=cls.second_user,expertise='Operations',is_approved=True,is_active=True)
        cls.day=timezone.localdate(timezone=ZoneInfo('Africa/Johannesburg'))+timedelta(days=5)
        cls.starts=datetime.combine(cls.day,time(10),tzinfo=ZoneInfo('Africa/Johannesburg'))

    def client_for(self,user):
        client=Client();client.force_login(user);return client

    def slot(self,**kwargs):
        return publish_slot(kwargs.get('mentor',self.mentor),kwargs.get('starts',self.starts),kwargs.get('ends',self.starts+timedelta(hours=1)))

    def book(self,user=None,slot=None,**extra):
        slot=slot or self.slot()
        return self.client_for(user or self.learner).post('/api/v1/academy/mentorship-bookings/',
            {'mentor':slot.mentor_id,'slot':slot.pk,'topic':'Private cash-flow session',**extra},content_type='application/json')

    def slots(self,user=None,mentor=None):
        return self.client_for(user or self.learner).get(f'/api/v1/academy/mentors/{(mentor or self.mentor).pk}/slots/?company=calendar-mentor')

    def test_mentor_publishes_date_time_and_duration_from_calendar_form(self):
        client=self.client_for(self.mentor_user)
        response=client.post('/academy/mentor-calendar/',{'date':self.day.isoformat(),'time':'10:00','duration':90})
        self.assertEqual(response.status_code,302)
        slot=MentorAvailability.objects.get()
        self.assertEqual(slot.starts_at,self.starts)
        self.assertEqual(slot.ends_at,self.starts+timedelta(minutes=90))
        self.assertContains(client.get(response.url),'10:00–11:30 SAST')
        public=self.slots().json()['slots'][0]
        self.assertEqual(public['date'],self.day.isoformat())
        self.assertEqual(public['label'],'10:00 – 11:30 SAST')

    def test_nonmentor_cannot_open_or_write_calendar_and_cannot_impersonate_owner(self):
        client=self.client_for(self.learner)
        self.assertEqual(client.get('/academy/mentor-calendar/').status_code,404)
        self.assertEqual(client.post('/academy/mentor-calendar/',{'date':self.day,'time':'10:00','duration':60,'mentor':self.mentor.pk}).status_code,404)
        other_client=self.client_for(self.second_user)
        other_client.post('/academy/mentor-calendar/',{'date':self.day,'time':'10:00','duration':60,'mentor':self.mentor.pk})
        self.assertEqual(MentorAvailability.objects.get().mentor_id,self.second.pk)

    def test_users_from_two_companies_see_same_free_slots_without_private_fields(self):
        slot=self.slot()
        a,b=self.slots(),self.slots(self.other)
        self.assertEqual(a.json(),b.json())
        self.assertEqual(set(a.json()['slots'][0]),{'id','starts_at','ends_at','date','label'})
        self.assertEqual(a.json()['slots'][0]['id'],slot.pk)

    def test_pending_request_globally_reserves_and_cannot_be_double_booked(self):
        slot=self.slot()
        self.assertEqual(self.book(slot=slot).status_code,201)
        self.assertEqual(self.slots(self.other).json()['slots'],[])
        response=self.book(self.other,slot=slot)
        self.assertEqual(response.status_code,400)
        self.assertEqual(MentorshipBooking.all_companies.filter(slot=slot).count(),1)

    def test_company_learner_and_time_are_server_owned(self):
        slot=self.slot()
        response=self.book(slot=slot,company=self.b.pk,learner=self.other.pk,status='accepted')
        self.assertEqual(response.status_code,201,response.content)
        booking=MentorshipBooking.all_companies.get()
        self.assertEqual(booking.company_id,self.a.pk)
        self.assertEqual(booking.learner_id,self.learner.pk)
        self.assertEqual(booking.requested_for,slot.starts_at)
        self.assertEqual(booking.status,'requested')
        self.assertEqual(datetime.fromisoformat(response.json()['ends_at'].replace('Z','+00:00')),slot.ends_at)

    def test_arbitrary_time_missing_slot_and_mismatched_time_are_rejected(self):
        slot=self.slot()
        client=self.client_for(self.learner)
        for data in ({'mentor':self.mentor.pk,'topic':'Unsupplied time'},
                     {'mentor':self.mentor.pk,'topic':'Arbitrary time','requested_for':(self.starts+timedelta(minutes=15)).isoformat()},
                     {'mentor':self.mentor.pk,'topic':'Tampered time','slot':slot.pk,'requested_for':(self.starts+timedelta(minutes=15)).isoformat()}):
            self.assertEqual(client.post('/api/v1/academy/mentorship-bookings/',data,content_type='application/json').status_code,400)
        response=client.post('/api/v1/academy/mentorship-bookings/',{'mentor':self.mentor.pk,'topic':'Exact legacy client time','requested_for':self.starts.isoformat()},content_type='application/json')
        self.assertEqual(response.status_code,201,response.content)
        self.assertEqual(MentorshipBooking.all_companies.get().slot_id,slot.pk)

    def test_wrong_mentor_and_self_booking_rejected(self):
        slot=self.slot()
        self.assertEqual(self.book(slot=slot,mentor=self.second.pk).status_code,400)
        self.assertEqual(self.book(self.mentor_user,slot=slot).status_code,400)

    def test_mentor_overlap_and_invalid_windows_rejected_adjacent_slots_allowed(self):
        self.slot()
        for starts,ends in [(self.starts+timedelta(minutes=30),self.starts+timedelta(minutes=90)),
                            (self.starts-timedelta(minutes=30),self.starts+timedelta(minutes=30)),
                            (self.starts,self.starts),
                            (timezone.now()-timedelta(days=1),timezone.now()-timedelta(days=1)+timedelta(hours=1)),
                            (self.starts,self.starts+timedelta(hours=5))]:
            with self.assertRaises(ValidationError):publish_slot(self.mentor,starts,ends)
        adjacent=publish_slot(self.mentor,self.starts+timedelta(hours=1),self.starts+timedelta(hours=2))
        self.assertTrue(adjacent.is_published)

    def test_pending_mentor_can_prepare_but_is_not_publicly_bookable(self):
        self.mentor.is_approved=False;self.mentor.save(update_fields=['is_approved'])
        slot=self.slot()
        self.assertEqual(self.slots().status_code,404)
        self.assertEqual(self.book(slot=slot).status_code,400)
        self.assertContains(self.client_for(self.mentor_user).get('/academy/mentor-calendar/'),'prepare your availability')

    def test_hidden_unverified_inactive_and_deactivated_mentors_not_public(self):
        slot=self.slot()
        for obj,field,value in [(self.mentor,'is_active',False),(self.mentor_user,'email_verified_at',None),
                                (self.mentor_user,'is_active',False),(self.m,'is_active',False)]:
            original=getattr(obj,field);setattr(obj,field,value);obj.save(update_fields=[field])
            self.assertEqual(self.slots().status_code,404)
            self.assertEqual(self.book(slot=slot).status_code,400)
            setattr(obj,field,original);obj.save(update_fields=[field])

    def test_withdraw_owner_only_and_reserved_slots_cannot_be_withdrawn(self):
        slot=self.slot()
        with self.assertRaises(ValidationError):withdraw_slot(self.second,slot.pk)
        self.book(slot=slot)
        with self.assertRaises(ValidationError):withdraw_slot(self.mentor,slot.pk)
        self.assertTrue(MentorAvailability.objects.get(pk=slot.pk).is_published)
        response=self.client_for(self.mentor_user).post('/academy/mentor-calendar/',{'action':'withdraw','slot':slot.pk})
        self.assertContains(response,'This slot is reserved')

    def test_withdraw_republish_and_past_slot_exclusion(self):
        slot=self.slot();withdraw_slot(self.mentor,slot.pk)
        self.assertEqual(self.slots().json()['slots'],[])
        self.assertEqual(self.book(slot=slot).status_code,400)
        self.assertEqual(self.slot().pk,slot.pk)
        MentorAvailability.objects.filter(pk=slot.pk).update(starts_at=timezone.now()-timedelta(hours=2),ends_at=timezone.now()-timedelta(hours=1))
        self.assertEqual(self.slots().json()['slots'],[])
        self.assertEqual(self.book(slot=slot).status_code,400)

    def test_accept_conversation_privacy_cancel_and_another_company_rebooks(self):
        slot=self.slot();response=self.book(slot=slot);booking_id=response.json()['id']
        mentor=self.client_for(self.mentor_user);learner=self.client_for(self.learner)
        path=f'/api/v1/academy/mentorship-bookings/{booking_id}/'
        self.assertEqual(mentor.post(path+'accept/').status_code,200)
        conversation=Conversation.all_companies.get(booking_id=booking_id)
        for user in (self.colleague,self.other,self.second_user):
            client=self.client_for(user)
            self.assertEqual(client.get(path+'?company=calendar-alpha').status_code,404)
            self.assertEqual(client.get(f'/api/v1/academy/conversations/{conversation.pk}/').status_code,404)
        self.assertEqual(learner.post(path+'cancel/').status_code,200)
        self.assertEqual(len(self.slots(self.other).json()['slots']),1)
        self.assertEqual(self.book(self.other,slot=slot).status_code,201)
        self.assertEqual(MentorshipBooking.all_companies.count(),2)
        self.assertTrue(Conversation.all_companies.filter(pk=conversation.pk).exists())

    def test_decline_releases_and_unassigned_mentor_cannot_respond(self):
        slot=self.slot();booking_id=self.book(slot=slot).json()['id']
        path=f'/api/v1/academy/mentorship-bookings/{booking_id}/'
        self.assertEqual(self.client_for(self.second_user).post(path+'decline/').status_code,404)
        self.assertEqual(self.client_for(self.mentor_user).post(path+'decline/').status_code,200)
        self.assertEqual(self.book(self.other,slot=slot).status_code,201)

    def test_database_rejects_duplicate_active_slot_even_for_different_times_companies(self):
        slot=self.slot();self.book(slot=slot)
        with self.assertRaises(IntegrityError),transaction.atomic(),company_context(self.b):
            MentorshipBooking.objects.create(learner=self.other,mentor=self.mentor,slot=slot,
                topic='Bypass serializer',requested_for=self.starts+timedelta(minutes=5))

    def test_legacy_reservations_block_new_overlapping_availability(self):
        with company_context(self.a):
            legacy=MentorshipBooking.objects.create(learner=self.learner,mentor=self.mentor,
                topic='Legacy requested session',requested_for=self.starts)
        with self.assertRaises(ValidationError):self.slot(starts=self.starts+timedelta(minutes=30),ends=self.starts+timedelta(minutes=90))
        slot=MentorAvailability.objects.create(mentor=self.mentor,starts_at=self.starts,ends_at=self.starts+timedelta(hours=1))
        self.assertEqual(self.slots(self.other).json()['slots'],[])
        self.assertEqual(self.book(self.other,slot=slot).status_code,400)
        legacy.status='cancelled';legacy.save(update_fields=['status'])
        self.assertEqual(len(self.slots().json()['slots']),1)

    def test_cancelled_history_does_not_move_when_republishing(self):
        slot=self.slot();booking_id=self.book(slot=slot).json()['id']
        self.client_for(self.learner).post(f'/api/v1/academy/mentorship-bookings/{booking_id}/cancel/')
        withdraw_slot(self.mentor,slot.pk)
        with self.assertRaises(ValidationError):publish_slot(self.mentor,self.starts,self.starts+timedelta(hours=2))
        self.assertEqual(self.slot().pk,slot.pk)

    def test_unverified_accounts_tokens_and_csrf_cannot_publish_or_book(self):
        slot=self.slot()
        self.learner.email_verified_at=None;self.learner.save(update_fields=['email_verified_at'])
        token=Token.objects.create(user=self.learner)
        client=Client(HTTP_AUTHORIZATION='Token '+token.key)
        self.assertEqual(client.get(f'/api/v1/academy/mentors/{self.mentor.pk}/slots/').status_code,403)
        mentor=Client(enforce_csrf_checks=True);mentor.force_login(self.mentor_user)
        self.assertEqual(mentor.post('/academy/mentor-calendar/',{'date':self.day,'time':'10:00','duration':60}).status_code,403)

    def test_sast_date_is_stable_for_slots_near_utc_midnight(self):
        starts=datetime.combine(self.day,time(0,30),tzinfo=ZoneInfo('Africa/Johannesburg'))
        self.slot(starts=starts,ends=starts+timedelta(minutes=30))
        self.assertEqual(self.slots().json()['slots'][0]['date'],self.day.isoformat())
        self.assertEqual(self.slots().json()['slots'][0]['label'],'00:30 – 01:00 SAST')

    def test_sessions_crossing_local_midnight_show_the_end_date(self):
        starts=datetime.combine(self.day,time(23,30),tzinfo=ZoneInfo('Africa/Johannesburg'))
        slot=self.slot(starts=starts,ends=starts+timedelta(hours=1))
        label=self.slots().json()['slots'][0]['label']
        self.assertIn((self.day+timedelta(days=1)).strftime('%d %b'),label)
        response=self.client_for(self.mentor_user).get('/academy/mentor-calendar/?date='+self.day.isoformat())
        self.assertContains(response,'23:30–00:30')
        self.assertContains(response,'('+str((self.day+timedelta(days=1)).day)+' ')
