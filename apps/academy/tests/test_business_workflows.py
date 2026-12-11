from apps.accounts.test_helpers import verified_user
from datetime import timedelta
from django.test import TestCase, Client
from django.utils import timezone
from rest_framework.authtoken.models import Token
from apps.accounts.models import User
from apps.companies.models import Company
from apps.companies.tenancy import company_context
from apps.academy.models import (MentorProfile, MentorAvailability, MentorshipBooking, Conversation, ChatMessage,
                                 AcademyEvent, EventRegistration, ForumPost, ForumReply, ForumCategory)


class BusinessParticipationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = Company.objects.create(name='Workflow Alpha', slug='workflow-alpha')
        cls.b = Company.objects.create(name='Workflow Bravo', slug='workflow-bravo')
        cls.m = Company.objects.create(name='Mentor Practice', slug='workflow-mentors')
        with company_context(cls.a):
            cls.owner = verified_user(User.objects,username='owner', password='Workflow-account-791!', role='admin')
            cls.colleague = verified_user(User.objects,username='colleague', password='Workflow-account-791!')
        with company_context(cls.b):
            cls.other = verified_user(User.objects,username='owner', password='Workflow-account-791!', role='admin')
        with company_context(cls.m):
            cls.mentor_user = verified_user(User.objects,username='mentor', password='Workflow-account-791!')
            cls.unassigned = verified_user(User.objects,username='unassigned', password='Workflow-account-791!')
        cls.mentor_user.first_name = 'Test'
        cls.mentor_user.last_name = 'Mentor'
        cls.mentor_user.save()
        cls.mentor = MentorProfile.objects.create(user=cls.mentor_user, expertise='Cash flow', biography='Business mentor', location='Centurion', technical_expertise='Finance', experience='SME mentoring', years_of_experience=5, industry_sector='Services', is_active=True, is_approved=True)
        cls.event = AcademyEvent.objects.create(company=cls.a, slug='workflow-event', title='Workshop', starts_at=timezone.now()+timedelta(days=8), capacity=1, is_published=True)
        cls.category = ForumCategory.objects.create(name='Workflow operations', slug='workflow-operations')

    def as_user(self, user):
        client = Client()
        client.force_login(user)
        return client

    def post(self, client, url, data=None):
        return client.post(url, data or {}, content_type='application/json')

    def booking(self):
        starts=timezone.now()+timedelta(days=5)
        slot=MentorAvailability.objects.create(mentor=self.mentor,starts_at=starts,ends_at=starts+timedelta(hours=1))
        response = self.post(self.as_user(self.owner), '/api/v1/academy/mentorship-bookings/', {
            'mentor': self.mentor.pk, 'topic': 'Private Alpha cash-flow question',
            'slot':slot.pk,
            'learner': self.other.pk, 'company': self.b.pk,
        })
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()['id']

    def test_cross_business_mentor_accepts_and_both_participants_message(self):
        booking_id = self.booking()
        booking = MentorshipBooking.all_companies.get(pk=booking_id)
        self.assertEqual(booking.company_id, self.a.pk)
        self.assertEqual(booking.learner_id, self.owner.pk)
        mentor_client = self.as_user(self.mentor_user)
        self.assertContains(mentor_client.get('/api/v1/academy/mentorship-bookings/?company=workflow-bravo'), 'Private Alpha')
        accepted = self.post(mentor_client, f'/api/v1/academy/mentorship-bookings/{booking_id}/accept/')
        self.assertEqual(accepted.status_code, 200, accepted.content)
        conversation = Conversation.all_companies.get(booking_id=booking_id)
        for user, body in ((self.owner, 'Learner private message'), (self.mentor_user, 'Mentor private reply')):
            response = self.post(self.as_user(user), '/api/v1/academy/messages/', {'conversation':conversation.pk, 'body':body, 'sender':self.other.pk})
            self.assertEqual(response.status_code, 201, response.content)
            self.assertEqual(response.json()['sender'], user.pk)
        self.assertEqual(set(ChatMessage.all_companies.values_list('company_id', flat=True)), {self.a.pk})
        for user in (self.owner, self.mentor_user):
            response = self.as_user(user).get(f'/api/v1/academy/conversations/{conversation.pk}/')
            self.assertContains(response, 'Learner private message')
            self.assertContains(response, 'Mentor private reply')

    def test_colleagues_other_businesses_and_unassigned_mentors_cannot_read_or_write(self):
        booking_id = self.booking()
        self.post(self.as_user(self.mentor_user), f'/api/v1/academy/mentorship-bookings/{booking_id}/accept/')
        conversation = Conversation.all_companies.get(booking_id=booking_id)
        for user in (self.colleague, self.other, self.unassigned):
            client = self.as_user(user)
            self.assertEqual(client.get(f'/api/v1/academy/mentorship-bookings/{booking_id}/?company={self.a.slug}').status_code, 404)
            self.assertEqual(client.get(f'/api/v1/academy/conversations/{conversation.pk}/').status_code, 404)
            self.assertEqual(self.post(client, '/api/v1/academy/messages/', {'conversation':conversation.pk, 'body':'forged'}).status_code, 400)

    def test_api_token_also_gets_only_explicit_mentor_bookings(self):
        booking_id = self.booking()
        token = Token.objects.create(user=self.mentor_user)
        client = Client(HTTP_AUTHORIZATION='Token '+token.key)
        response = client.get('/api/v1/academy/mentorship-bookings/?company=workflow-bravo')
        self.assertContains(response, 'Private Alpha')
        self.assertEqual(self.post(client, f'/api/v1/academy/mentorship-bookings/{booking_id}/accept/').status_code, 200)

    def test_only_mentor_can_respond_and_cancelled_slots_are_released(self):
        booking_id = self.booking()
        owner_client = self.as_user(self.owner)
        self.assertEqual(self.post(owner_client, f'/api/v1/academy/mentorship-bookings/{booking_id}/accept/').status_code, 403)
        original = MentorshipBooking.all_companies.get(pk=booking_id)
        duplicate = {'mentor':self.mentor.pk, 'topic':'Conflicting slot', 'requested_for':original.requested_for.isoformat()}
        self.assertEqual(self.post(self.as_user(self.other), '/api/v1/academy/mentorship-bookings/', duplicate).status_code, 400)
        self.assertEqual(self.post(owner_client, f'/api/v1/academy/mentorship-bookings/{booking_id}/cancel/').status_code, 200)
        self.assertEqual(self.post(self.as_user(self.other), '/api/v1/academy/mentorship-bookings/', duplicate).status_code, 201)

    def test_booking_past_time_unapproved_mentor_and_self_booking_are_rejected(self):
        client = self.as_user(self.owner)
        data = {'mentor':self.mentor.pk, 'topic':'Question', 'requested_for':(timezone.now()-timedelta(days=1)).isoformat()}
        self.assertEqual(self.post(client, '/api/v1/academy/mentorship-bookings/', data).status_code, 400)

        data.pop('requested_for')
        self.assertEqual(self.post(self.as_user(self.mentor_user), '/api/v1/academy/mentorship-bookings/', data).status_code, 400)
        self.mentor.is_approved = False
        self.mentor.save()
        self.assertEqual(self.post(client, '/api/v1/academy/mentorship-bookings/', data).status_code, 400)

    def test_decline_is_final_and_releases_the_requested_slot(self):
        booking_id = self.booking()
        original = MentorshipBooking.all_companies.get(pk=booking_id)
        mentor = self.as_user(self.mentor_user)
        self.assertEqual(self.post(mentor, f'/api/v1/academy/mentorship-bookings/{booking_id}/decline/').status_code, 200)
        self.assertEqual(self.post(mentor, f'/api/v1/academy/mentorship-bookings/{booking_id}/accept/').status_code, 400)
        self.assertFalse(Conversation.all_companies.filter(booking_id=booking_id).exists())
        response = self.post(self.as_user(self.other), '/api/v1/academy/mentorship-bookings/', {
            'mentor':self.mentor.pk,'topic':'Released slot','requested_for':original.requested_for.isoformat()})
        self.assertEqual(response.status_code, 201, response.content)

    def test_cancellation_keeps_history_and_closes_new_messages(self):
        booking_id = self.booking()
        owner = self.as_user(self.owner)
        self.post(self.as_user(self.mentor_user), f'/api/v1/academy/mentorship-bookings/{booking_id}/accept/')
        conversation = Conversation.all_companies.get(booking_id=booking_id)
        self.assertEqual(self.post(owner, '/api/v1/academy/messages/', {'conversation':conversation.pk,'body':'Keep this history'}).status_code, 201)
        self.post(owner, f'/api/v1/academy/mentorship-bookings/{booking_id}/cancel/')
        self.assertContains(owner.get(f'/api/v1/academy/conversations/{conversation.pk}/'), 'Keep this history')
        self.assertEqual(self.post(owner, '/api/v1/academy/messages/', {'conversation':conversation.pk,'body':'Closed'}).status_code, 400)

    def test_same_business_can_rebook_its_cancelled_slot(self):
        booking_id = self.booking()
        booking = MentorshipBooking.all_companies.get(pk=booking_id)
        client = self.as_user(self.owner)
        self.post(client, f'/api/v1/academy/mentorship-bookings/{booking_id}/cancel/')
        response = self.post(client, '/api/v1/academy/mentorship-bookings/', {
            'mentor':self.mentor.pk,'topic':'Rebook my cancelled slot','requested_for':booking.requested_for.isoformat()})
        self.assertEqual(response.status_code, 201, response.content)

    def test_event_capacity_is_company_scoped_idempotent_and_cancellation_releases_place(self):
        path = f'/api/v1/academy/events/{self.event.slug}/register/'
        owner, colleague, outsider = (self.as_user(user) for user in (self.owner, self.colleague, self.other))
        self.assertEqual(self.post(owner, path).status_code, 201)
        self.assertEqual(self.post(owner, path).status_code, 200)
        self.assertEqual(self.post(colleague, path).status_code, 400)
        self.assertEqual(self.post(outsider, path).status_code, 404)
        self.assertEqual(outsider.get('/api/v1/academy/events/').json()['results'], [])
        self.assertEqual(EventRegistration.all_companies.count(), 1)
        self.assertTrue(owner.get('/api/v1/academy/events/').json()['results'][0]['is_registered'])
        self.assertFalse(colleague.get('/api/v1/academy/events/').json()['results'][0]['is_registered'])
        self.assertEqual(self.post(owner, path.replace('/register/', '/unregister/')).status_code, 204)
        self.assertEqual(self.post(colleague, path).status_code, 201)
        self.assertEqual(EventRegistration.all_companies.get().company_id, self.a.pk)

    def test_past_unpublished_and_zero_capacity_events_are_not_registerable(self):
        client = self.as_user(self.owner)
        for values in ({'starts_at':timezone.now()-timedelta(days=1)}, {'is_published':False}, {'capacity':0}):
            event = AcademyEvent.objects.create(slug='check-'+str(len(values))+str(AcademyEvent.objects.count()), title='Restricted event', starts_at=timezone.now()+timedelta(days=1), is_published=True)
            for key, value in values.items(): setattr(event, key, value)
            event.save()
            self.assertIn(self.post(client, f'/api/v1/academy/events/{event.slug}/register/').status_code, (400,404))

    def test_community_posts_replies_and_identity_are_company_scoped(self):
        a, colleague, b = self.as_user(self.owner), self.as_user(self.colleague), self.as_user(self.other)
        response = self.post(a, '/api/v1/academy/forum/posts/', {'title':'Alpha private discussion', 'body':'Only our business', 'category':self.category.pk, 'author':self.other.pk, 'company':self.b.pk})
        self.assertEqual(response.status_code, 201, response.content)
        post_id = response.json()['id']
        self.assertContains(colleague.get('/api/v1/academy/forum/posts/'), 'Alpha private discussion')
        self.assertNotContains(b.get('/api/v1/academy/forum/posts/?company=workflow-alpha'), 'Alpha private discussion')
        self.assertEqual(self.post(b, '/api/v1/academy/forum/replies/', {'post':post_id, 'body':'Forged'}).status_code, 400)
        self.assertEqual(self.post(colleague, '/api/v1/academy/forum/replies/', {'post':post_id, 'body':'Saved colleague reply'}).status_code, 201)
        self.assertContains(a.get('/api/v1/academy/forum/posts/'), 'Saved colleague reply')
        post = ForumPost.all_companies.get(pk=post_id)
        self.assertEqual((post.author_id,post.company_id), (self.owner.pk,self.a.pk))
        with company_context(self.a):
            post.is_locked = True
            post.save()
        self.assertEqual(self.post(colleague, '/api/v1/academy/forum/replies/', {'post':post_id, 'body':'Locked reply'}).status_code, 400)

    def test_hidden_replies_do_not_leak_in_post_payload(self):
        with company_context(self.a):
            post = ForumPost.objects.create(author=self.owner,title='Visible',body='Discussion')
            ForumReply.objects.create(author=self.colleague,post=post,body='HIDDEN-REPLY',is_hidden=True)
        self.assertNotContains(self.as_user(self.owner).get('/api/v1/academy/forum/posts/'), 'HIDDEN-REPLY')
