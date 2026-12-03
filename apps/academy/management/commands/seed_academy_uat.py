"""Local-only, repeatable acceptance data. Never reset existing account passwords."""
import json
import secrets
from datetime import timedelta
from pathlib import Path
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from apps.accounts.models import User
from apps.companies.models import Company
from apps.companies.tenancy import company_context
from apps.academy.models import (MentorProfile, MentorshipBooking, Conversation, ChatMessage, AcademyEvent, EventCategory, ForumCategory,
    ForumPost, ForumReply, LearningPath, Course, CourseModule, AcademyResource,
    FundingOpportunity, Diagnostic, DiagnosticCategory, DiagnosticQuestion, DiagnosticOption)


class Command(BaseCommand):
    help = 'Seed isolated local UAT businesses, approved/pending mentors and academy content.'

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError('Acceptance data may only be seeded in local development.')
        credentials_path = Path(settings.BASE_DIR) / '.academy-uat-credentials.json'
        credentials = json.loads(credentials_path.read_text(encoding='utf-8')) if credentials_path.exists() else {'password':secrets.token_urlsafe(24), 'accounts':[]}
        accounts = []
        companies = {}
        for code, name in [('uat-alpha','UAT Alpha Bakery'),('uat-bravo','UAT Bravo Services'),('uat-mentors','UAT Mentor Practice')]:
            companies[code], _ = Company.objects.get_or_create(slug=code, defaults={'name':name})
        specs = [('uat-alpha','owner','Amina','Alpha','admin'), ('uat-alpha','colleague','Thabo','Alpha','staff'),
                 ('uat-bravo','owner','Bongi','Bravo','admin'), ('uat-bravo','colleague','Dineo','Bravo','staff'),
                 ('uat-mentors','mentor','Naledi','Mentor','staff'), ('uat-mentors','pending','Sipho','Applicant','staff')]
        original = Company.objects.get(is_original=True)
        users = {}
        for code, username, first, last, role in specs + [(original.slug,'uat.reviewer','UAT','Reviewer','admin')]:
            company = companies.get(code, original)
            with company_context(company):
                user, created = User.objects.get_or_create(username=username, defaults={'company':company,'first_name':first,'last_name':last,'role':role,'email':f'{username}.{code}@example.test'})
                if created:
                    user.set_password(credentials['password'])
                    user.save()
            users[(code,username)] = user
            accounts.append({'company':code,'username':username,'role':role})
        for username, approved in [('mentor',True),('pending',False)]:
            MentorProfile.objects.get_or_create(user=users[('uat-mentors',username)], defaults={'expertise':'Cash flow and business growth','industries':'Retail and services','biography':'Acceptance-test mentor profile, not a real service provider.','availability':'Weekdays, 09:00–15:00 SAST','is_approved':approved,'is_active':approved})
        category, _ = EventCategory.objects.get_or_create(slug='uat-workshops', defaults={'name':'UAT business workshops'})
        day = (timezone.now()+timedelta(days=21)).replace(hour=8,minute=0,second=0,microsecond=0)
        mentor = MentorProfile.objects.get(user=users[('uat-mentors','mentor')])
        for code, status, offset in [('uat-alpha','accepted',2),('uat-bravo','requested',3)]:
            with company_context(companies[code]):
                booking, _ = MentorshipBooking.objects.get_or_create(
                    learner=users[(code,'owner')],mentor=mentor,topic=f'UAT seeded {code} planning session',
                    defaults={'requested_for':day+timedelta(days=offset),'status':status})
                if booking.status == 'accepted':
                    conversation, _ = Conversation.objects.get_or_create(booking=booking)
                    ChatMessage.objects.get_or_create(conversation=conversation,sender=users[('uat-mentors','mentor')],body='Welcome. Please bring your latest cash-flow questions to our session.')
        for slug, title, capacity in [('uat-growth-workshop','UAT Growth Workshop',30), ('uat-one-seat','UAT One-seat Clinic',1)]:
            AcademyEvent.objects.update_or_create(slug=slug, defaults={'title':title,'category':category,'description':'Local acceptance event. No external event or invitation is created.','starts_at':day,'ends_at':day+timedelta(hours=2),'capacity':capacity,'venue':'Online acceptance room','is_published':True})
        forum_category, _ = ForumCategory.objects.get_or_create(slug='uat-operations', defaults={'name':'UAT Operations'})
        for code in ('uat-alpha','uat-bravo'):
            with company_context(companies[code]):
                post, _ = ForumPost.objects.get_or_create(author=users[(code,'owner')],title=f'{companies[code].name}: private operations discussion', defaults={'category':forum_category,'body':f'Acceptance data for {code} only. Discuss your next business milestone.'})
                ForumReply.objects.get_or_create(post=post,author=users[(code,'colleague')],body='Our business team can see this saved reply.')
        path, _ = LearningPath.objects.get_or_create(slug='uat-business-basics',defaults={'title':'UAT Business Basics','description':'Acceptance-test learning path','business_stage':'foundations','is_published':True})
        course, _ = Course.objects.get_or_create(slug='uat-cash-flow',defaults={'path':path,'title':'UAT Cash Flow Essentials','description':'A short account-backed acceptance course.','instructor_name':'UAT Academy','duration_minutes':15,'is_published':True})
        CourseModule.objects.get_or_create(course=course,position=0,defaults={'title':'Plan next week’s cash flow','module_type':'article','body':'List expected income and essential expenses. Keep a buffer for uncertainty.','is_published':True})
        AcademyResource.objects.get_or_create(slug='uat-cash-flow-checklist',defaults={'title':'UAT Cash Flow Checklist','description':'Acceptance resource without an external download.','is_published':True})
        FundingOpportunity.objects.get_or_create(slug='uat-funding-readiness',defaults={'title':'UAT Funding Readiness','provider':'Acceptance data','description':'Illustrative opportunity for interface testing only.','eligibility':'Not a live funding offer.','is_published':True})
        diagnostic, _ = Diagnostic.objects.get_or_create(slug='uat-business-check',defaults={'title':'UAT Business Check','is_published':True})
        diagnostic_category, _ = DiagnosticCategory.objects.get_or_create(slug='uat-planning',defaults={'name':'UAT Planning'})
        question, _ = DiagnosticQuestion.objects.get_or_create(diagnostic=diagnostic,position=0,defaults={'category':diagnostic_category,'prompt':'Do you maintain a cash-flow forecast?'})
        for position,(label,score) in enumerate([('Not yet',0),('Yes, regularly',100)]):
            DiagnosticOption.objects.get_or_create(question=question,position=position,defaults={'label':label,'score':score})
        credentials['accounts'] = accounts
        credentials_path.write_text(json.dumps(credentials,indent=2),encoding='utf-8')
        self.stdout.write(self.style.SUCCESS('Seeded isolated UAT data. Local sign-in details are in .academy-uat-credentials.json (keep private; never deploy).'))
