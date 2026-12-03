import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from apps.accounts.models import User
from apps.academy.models import MentorProfile, ForumPost, MentorshipBooking, ChatMessage


class AcademyAcceptanceSeedTests(TestCase):
    def test_seed_preserves_existing_accounts_and_does_not_duplicate_participation(self):
        with TemporaryDirectory(dir=settings.BASE_DIR) as root, override_settings(DEBUG=True, BASE_DIR=Path(root)):
            call_command('seed_academy_uat', stdout=StringIO())
            credentials = json.loads((Path(root)/'.academy-uat-credentials.json').read_text())
            user = User.all_companies.get(company__slug='uat-alpha',username='owner')
            self.assertTrue(user.check_password(credentials['password']))
            user.set_password('Changed-UAT-password-985!')
            user.save()
            counts = (User.all_companies.count(),MentorProfile.objects.count(),ForumPost.all_companies.count(),MentorshipBooking.all_companies.count(),ChatMessage.all_companies.count())
            call_command('seed_academy_uat', stdout=StringIO())
            self.assertEqual(counts,(User.all_companies.count(),MentorProfile.objects.count(),ForumPost.all_companies.count(),MentorshipBooking.all_companies.count(),ChatMessage.all_companies.count()))
            user.refresh_from_db()
            self.assertTrue(user.check_password('Changed-UAT-password-985!'))

    @override_settings(DEBUG=False)
    def test_seed_refuses_production(self):
        with self.assertRaises(CommandError):
            call_command('seed_academy_uat',stdout=StringIO())
