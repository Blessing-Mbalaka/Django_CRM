from apps.accounts.test_helpers import verified_user
from datetime import timedelta
from django.utils import timezone
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import User
from apps.academy.models import (
    AcademyEvent, AcademyResource, Certificate, Conversation, Course,
    CourseEnrollment, CourseModule, Diagnostic, DiagnosticCategory,
    DiagnosticOption, DiagnosticQuestion, EventRegistration, ForumCategory,
    ForumPost, FundingOpportunity, LearningPath, MentorProfile,
    MentorshipBooking, OpportunityCategory,
)


class AcademyCatalogueApiTests(APITestCase):
    def setUp(self):
        self.user = verified_user(User.objects,username='academy-learner', password='test-pass-123')
        self.client.force_authenticate(self.user)
        self.path = LearningPath.objects.create(
            slug='foundations',
            title='Entrepreneurship Foundations',
            business_stage=LearningPath.BusinessStage.FOUNDATIONS,
            position=1,
            is_published=True,
        )
        self.course = Course.objects.create(
            path=self.path,
            slug='idea-generation',
            title='Idea Generation',
            description='Choose one customer problem to investigate.',
            learning_outcome='Evaluate a business idea.',
            instructor_name='Academy facilitator',
            level=Course.Level.BEGINNER,
            duration_minutes=60,
            position=2,
            is_published=True,
        )
        CourseModule.objects.create(
            course=self.course,
            title='Second lesson',
            module_type=CourseModule.Type.ARTICLE,
            body='Read this second.',
            position=2,
            is_published=True,
        )
        CourseModule.objects.create(
            course=self.course,
            title='Video introduction',
            module_type=CourseModule.Type.VIDEO,
            video_url='https://www.youtube.com/watch?v=M7lc1UVf-VE',
            position=1,
            is_published=True,
        )
        CourseModule.objects.create(
            course=self.course,
            title='Draft lesson',
            module_type=CourseModule.Type.ARTICLE,
            body='Do not expose this.',
            position=3,
            is_published=False,
        )

    def test_paths_and_courses_return_only_published_content(self):
        draft_path = LearningPath.objects.create(
            slug='draft-path',
            title='Draft path',
            business_stage=LearningPath.BusinessStage.BUILD,
            position=2,
            is_published=False,
        )
        Course.objects.create(
            path=draft_path,
            slug='draft-course',
            title='Draft course',
            description='Hidden',
            instructor_name='Hidden',
            duration_minutes=30,
            position=1,
            is_published=True,
        )

        paths = self.client.get('/api/v1/academy/paths/')
        courses = self.client.get('/api/v1/academy/courses/')

        self.assertEqual(paths.status_code, status.HTTP_200_OK)
        self.assertEqual([item['slug'] for item in paths.data['results']], ['foundations'])
        self.assertEqual(courses.status_code, status.HTTP_200_OK)
        self.assertEqual([item['slug'] for item in courses.data['results']], ['idea-generation'])

    def test_courses_can_be_filtered_by_path_slug(self):
        response = self.client.get('/api/v1/academy/courses/?path=foundations')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['results'][0]['path']['slug'], 'foundations')

    @override_settings(ALLOWED_HOSTS=['academy.example.org', 'testserver'])
    def test_course_detail_has_ordered_published_modules_and_request_origin(self):
        response = self.client.get(
            '/api/v1/academy/courses/idea-generation/',
            HTTP_HOST='academy.example.org',
            secure=True,
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [module['title'] for module in response.data['modules']],
            ['Video introduction', 'Second lesson'],
        )
        self.assertEqual(
            response.data['modules'][0]['video_embed_url'],
            'https://www.youtube-nocookie.com/embed/M7lc1UVf-VE?origin=https%3A%2F%2Facademy.example.org',
        )

    def test_anonymous_user_cannot_read_catalogue(self):
        self.client.force_authenticate(None)

        response = self.client.get('/api/v1/academy/courses/')

        self.assertIn(response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

    def test_api_root_advertises_academy_catalogue(self):
        response = self.client.get('/api/v1/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data['endpoints']['academy_paths'].endswith('/api/v1/academy/paths/'))
        self.assertTrue(response.data['endpoints']['academy_courses'].endswith('/api/v1/academy/courses/'))


class AcademyFunctionalApiTests(APITestCase):
    def setUp(self):
        self.user = verified_user(User.objects,username='member', password='test-pass-123')
        self.other = verified_user(User.objects,username='other', password='test-pass-123')
        self.mentor_user = verified_user(User.objects,username='mentor', password='test-pass-123')
        self.client.force_authenticate(self.user)
        path = LearningPath.objects.create(
            slug='build', title='Build', business_stage='build', is_published=True,
        )
        self.course = Course.objects.create(
            path=path, slug='cash-flow', title='Cash flow', description='Learn cash flow.',
            instructor_name='Coach', duration_minutes=45, passing_grade=70,
            certificate_enabled=True, is_published=True,
        )
        self.article = CourseModule.objects.create(
            course=self.course, title='Read', module_type='article', position=1,
            is_required=True, is_published=True,
        )

    def test_learner_can_enrol_complete_and_receive_certificate(self):
        enrolled = self.client.post(f'/api/v1/academy/courses/{self.course.slug}/enrol/')
        enrollment_id = enrolled.data['id']
        completed = self.client.post(
            f'/api/v1/academy/enrollments/{enrollment_id}/complete-module/',
            {'module': self.article.id}, format='json',
        )

        self.assertEqual(enrolled.status_code, status.HTTP_201_CREATED)
        self.assertEqual(completed.status_code, status.HTTP_200_OK)
        self.assertEqual(completed.data['status'], CourseEnrollment.Status.PASSED)
        self.assertEqual(Certificate.objects.get(enrollment_id=enrollment_id).enrollment.user, self.user)

    def test_user_cannot_access_another_learners_enrollment(self):
        enrollment = CourseEnrollment.objects.create(user=self.other, course=self.course)

        response = self.client.get(f'/api/v1/academy/enrollments/{enrollment.id}/')

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_diagnostic_submission_uses_authenticated_user(self):
        diagnostic = Diagnostic.objects.create(slug='readiness', title='Readiness', is_published=True)
        category = DiagnosticCategory.objects.create(name='Finance', slug='finance')
        question = DiagnosticQuestion.objects.create(diagnostic=diagnostic, category=category, prompt='Ready?')
        option = DiagnosticOption.objects.create(question=question, label='Yes', score=100)

        response = self.client.post(
            f'/api/v1/academy/diagnostics/{diagnostic.slug}/submit/',
            {'answers': {str(question.id): option.id}, 'user': self.other.id}, format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data['user'], self.user.id)

    def test_event_registration_is_idempotent(self):
        event = AcademyEvent.objects.create(
            slug='webinar', title='Webinar', starts_at=timezone.now()+timedelta(days=7), is_published=True,
        )
        first = self.client.post(f'/api/v1/academy/events/{event.slug}/register/')
        second = self.client.post(f'/api/v1/academy/events/{event.slug}/register/')

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(EventRegistration.objects.filter(event=event, user=self.user).count(), 1)

    def test_forum_author_is_always_authenticated_user_and_category_filter_works(self):
        finance = ForumCategory.objects.create(name='Finance', slug='finance')
        ForumCategory.objects.create(name='Sales', slug='sales')
        response = self.client.post('/api/v1/academy/forum/posts/', {
            'category': finance.id, 'title': 'Help', 'body': 'A question', 'author': self.other.id,
        }, format='json')
        listing = self.client.get('/api/v1/academy/forum/posts/?category=finance')

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(ForumPost.objects.get().author, self.user)
        self.assertEqual(listing.data['count'], 1)

    def test_only_conversation_participants_can_read_or_send_messages(self):
        mentor = MentorProfile.objects.create(user=self.mentor_user, expertise='Finance', is_active=True)
        booking = MentorshipBooking.objects.create(learner=self.user, mentor=mentor, topic='Cash flow', status=MentorshipBooking.Status.ACCEPTED)
        conversation = Conversation.objects.create(booking=booking)
        sent = self.client.post('/api/v1/academy/messages/', {
            'conversation': conversation.id, 'body': 'Hello', 'sender': self.other.id,
        }, format='json')
        self.assertEqual(sent.status_code, status.HTTP_201_CREATED)
        self.assertEqual(sent.data['sender'], self.user.id)

        self.client.force_authenticate(self.other)
        denied = self.client.get(f'/api/v1/academy/conversations/{conversation.id}/')
        self.assertEqual(denied.status_code, status.HTTP_404_NOT_FOUND)

    def test_only_mentor_can_accept_booking_and_open_conversation(self):
        mentor = MentorProfile.objects.create(user=self.mentor_user, expertise='Finance', is_active=True)
        booking = MentorshipBooking.objects.create(learner=self.user, mentor=mentor, topic='Cash flow')

        denied = self.client.post(f'/api/v1/academy/mentorship-bookings/{booking.id}/accept/')
        self.client.force_authenticate(self.mentor_user)
        accepted = self.client.post(f'/api/v1/academy/mentorship-bookings/{booking.id}/accept/')

        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(accepted.status_code, status.HTTP_200_OK)
        booking.refresh_from_db()
        self.assertEqual(booking.status, MentorshipBooking.Status.ACCEPTED)
        self.assertTrue(Conversation.objects.filter(booking=booking).exists())

    def test_published_funding_and_resources_are_api_driven(self):
        category = OpportunityCategory.objects.create(name='Grant', slug='grant')
        FundingOpportunity.objects.create(
            category=category, slug='growth-grant', title='Growth Grant', provider='Fund', is_published=True,
        )
        AcademyResource.objects.create(slug='cash-flow-template', title='Cash flow template', is_published=True)

        funding = self.client.get('/api/v1/academy/funding/?category=grant')
        resources = self.client.get('/api/v1/academy/resources/')

        self.assertEqual(funding.data['results'][0]['slug'], 'growth-grant')
        self.assertEqual(resources.data['results'][0]['slug'], 'cash-flow-template')
