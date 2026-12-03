"""Opt-in browser acceptance using isolated fixtures and rendered Django pages.

Run with SME_RECOMMENDATION_BROWSER_TEST=1, then run
node tests/browser/test_recommendation_tiles.cjs. No production records are touched.
"""
import json
import os
import tempfile
from pathlib import Path
from unittest import skipUnless

from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import User
from apps.accounts.test_helpers import verified_user
from apps.academy.models import FundingOpportunity, MentorProfile
from apps.companies.models import Company


@skipUnless(os.environ.get('SME_RECOMMENDATION_BROWSER_TEST') == '1', 'Explicit browser opt-in required.')
@override_settings(ALLOWED_HOSTS=['testserver', 'localhost'])
class RecommendationBrowserTests(TestCase):
    def test_export_isolated_pages_for_browser_acceptance(self):
        company = Company.objects.create(name='Browser business', slug='recommendations-browser', industry='Finance', interests='Cash flow', location='Centurion')
        owner = verified_user(User.objects, company=company, username='recommendations-owner', role='admin')
        practice = Company.objects.create(name='Mentor practice', slug='recommendations-practice')
        mentor_user = verified_user(User.objects, company=practice, username='recommendations-mentor', first_name='Nomsa', last_name='Dube')
        mentor = MentorProfile.objects.create(user=mentor_user, industry_sector='Finance', expertise='Cash flow', technical_expertise='Cash flow', biography='Helping businesses plan sustainable growth. ' * 30, experience='Finance and business coaching.', location='Centurion', is_active=True, is_approved=True)
        FundingOpportunity.objects.create(slug='browser-tender', title='Business support services', provider='Example municipality', funding_type='tender', country='South Africa', description='Support for growing businesses.', external_id='SOURCE-123', source_status='open', application_url='https://example.org/notice', is_published=True)
        self.client.force_login(owner)
        mentor_url = reverse('academy:mentor_matching')
        funding_url = reverse('academy:funding_directory')
        requests = [mentor_url, funding_url, funding_url + '?view=tiles', funding_url + '?view=table', funding_url + '?view=table&type=tender', funding_url + '?view=tiles&type=tender']
        rendered = {}
        for url in requests:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            rendered[url] = bytes(response.content)

        opportunity = FundingOpportunity.objects.get(slug='browser-tender')
        detail_url = reverse('academy:funding_detail', args=[opportunity.pk])
        rendered[detail_url] = bytes(self.client.get(detail_url).content)

        destination = Path(os.environ.get('SME_RECOMMENDATION_BROWSER_OUTPUT', str(Path(tempfile.gettempdir()) / 'sme-recommendation-pages.json')))
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps({
            'pages': {url: html.decode('utf-8') for url, html in rendered.items()},
            'mentor_id': mentor.pk,
            'opportunity_id': opportunity.pk,
            'detail_url': detail_url,
        }), encoding='utf-8')
        print(f'Browser fixtures: {destination}')
