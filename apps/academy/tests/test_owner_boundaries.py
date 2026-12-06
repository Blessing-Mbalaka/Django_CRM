import csv
import io
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from apps.accounts.models import User
from apps.accounts.test_helpers import verified_user
from apps.companies.models import Company
from apps.academy.models import AcademyEvent
from apps.academy.event_import import EVENT_CSV_HEADERS


class OwnerBoundaryTests(TestCase):
    def setUp(self):
        self.a = Company.objects.create(name='Owner A', slug='owner-a')
        self.b = Company.objects.create(name='Owner B', slug='owner-b')
        self.owner = verified_user(User.objects, company=self.a, username='owner', role='admin')
        self.other = verified_user(User.objects, company=self.b, username='other', role='admin')
        self.platform = verified_user(User.objects, company=self.a, username='platform', role='admin', is_superuser=True)
        self.api = APIClient()

    def test_content_management_and_ai_configuration_require_superuser(self):
        self.api.force_authenticate(self.owner)
        for name in ('academy-manage-mentor-list', 'academy-manage-course-list'):
            self.assertEqual(self.api.get(reverse(name)).status_code, 403)
        self.assertEqual(self.api.patch('/api/v1/ai/studio/configuration/', {'model':'changed'}).status_code, 403)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get('/ai/studio/configuration/').status_code, 404)
        self.assertEqual(self.client.get('/ai/studio/').status_code, 200)
        self.assertNotContains(self.client.get('/academy/'), 'data-route="manage"')
        self.assertNotContains(self.client.get('/academy/funding/'), 'Import sources')
        self.api.force_authenticate(self.platform)
        self.assertEqual(self.api.get(reverse('academy-manage-mentor-list')).status_code, 200)

    def test_company_calendar_reads_details_and_imports_are_isolated(self):
        foreign = AcademyEvent.all_companies.create(company=self.b, slug='same', title='Other company', starts_at=timezone.now(), is_published=True)
        for user in (self.owner, self.platform):
            self.api.force_authenticate(user)
            response = self.api.get(reverse('academy-event-list'))
            rows = response.data.get('results', []) if isinstance(response.data, dict) else response.data
            self.assertEqual(rows, [])
            self.assertEqual(self.api.get(reverse('academy-event-detail', args=[foreign.pk])).status_code, 404)
            self.assertEqual(self.api.patch(reverse('academy-manage-event-detail', args=[foreign.pk]), {'title':'attack'}).status_code, 404)
        self.api.force_authenticate(self.owner)
        row = {**dict.fromkeys(EVENT_CSV_HEADERS, ''), 'slug':'same','title':'My event','starts_at':'2027-02-01T09:00:00+02:00','is_published':'true'}
        output = io.StringIO(); writer = csv.DictWriter(output,fieldnames=EVENT_CSV_HEADERS); writer.writeheader(); writer.writerow(row)
        response = self.api.post(reverse('academy-manage-event-list')+'import-csv/', {'file':SimpleUploadedFile('events.csv',output.getvalue().encode())},format='multipart')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(AcademyEvent.all_companies.get(company=self.a).title, 'My event')
        foreign.refresh_from_db(); self.assertEqual(foreign.title,'Other company')

    def test_account_sidebars_and_retired_registry_links(self):
        self.client.force_login(self.owner)
        for url in ('/accounts/profile/', '/accounts/change-password/'):
            response = self.client.get(url)
            self.assertContains(response, 'id="crmSidebar"')
            self.assertContains(response, '/academy/#learning')
        response = self.client.get('/find-smes/')
        self.assertNotContains(response, 'FindSMEs.upload()')
        self.assertNotContains(response, 'my-business/')
        self.assertNotContains(response, '#csv-import')
        self.assertRedirects(self.client.get('/find-smes/my-business/'), '/find-smes/')
