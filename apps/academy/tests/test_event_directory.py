import csv
import io

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.urls import reverse
from rest_framework.test import APITestCase

from apps.accounts.test_helpers import verified_user
from apps.academy.event_import import EVENT_CSV_HEADERS
from apps.academy.models import AcademyEvent
from apps.companies.models import Company


class EventDirectoryTests(APITestCase):
    def setUp(self):
        users = get_user_model()
        self.manager = verified_user(users.objects, username='calendar-manager', password='pass', role='admin')
        self.reader = verified_user(users.objects, username='calendar-reader', password='pass', role='staff')
        self.base = reverse('academy-manage-event-list')

    def upload(self, action, rows):
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=EVENT_CSV_HEADERS)
        writer.writeheader()
        writer.writerows(rows)
        return self.client.post(self.base + action + '/', {'file': SimpleUploadedFile(
            'events.csv', output.getvalue().encode(), content_type='text/csv')}, format='multipart')

    def row(self, **changes):
        return {**dict.fromkeys(EVENT_CSV_HEADERS, ''), 'slug': 'shared-expo',
                'title': 'Shared SME Expo', 'starts_at': '2027-02-04T00:00:00+02:00',
                'ends_at': '2027-02-05T23:59:59+02:00', 'kind': 'external',
                'all_day': 'true', 'is_published': 'true', **changes}

    def test_template_preview_import_update_and_invalid_batch_rollback(self):
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.client.get(self.base+'csv-template/').status_code, 200)
        self.assertEqual(self.upload('preview-csv', [self.row()]).status_code, 200)
        self.assertFalse(AcademyEvent.objects.exists())
        result = self.upload('import-csv', [self.row()])
        self.assertEqual(result.status_code, 200, result.data)
        event = AcademyEvent.objects.get()
        self.assertTrue(event.all_day)
        self.assertEqual(self.upload('import-csv', [self.row(title='Updated expo')]).status_code, 200)
        self.assertEqual(AcademyEvent.objects.count(), 1)
        self.assertEqual(AcademyEvent.objects.get().title, 'Updated expo')
        result = self.upload('import-csv', [self.row(title='Should not save'), self.row(slug='invalid', kind='incorrect')])
        self.assertEqual(result.status_code, 400)
        self.assertEqual(AcademyEvent.objects.get().title, 'Updated expo')
        self.assertEqual(self.upload('import-csv', [self.row(), self.row()]).status_code, 400)
        self.assertEqual(self.upload('import-csv', [self.row(ends_at='2026-01-01T00:00:00+02:00')]).status_code, 400)

    def test_company_readers_only_see_their_company_and_cannot_write_or_import(self):
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.upload('import-csv', [self.row()]).status_code, 200)
        self.upload('import-csv', [self.row(slug='hidden', is_published='false')])
        other = Company.objects.create(name='Calendar second company', slug='calendar-second')
        outsider = verified_user(get_user_model().objects, username='calendar-other', role='staff', company=other)
        for user in (self.reader, outsider):
            self.client.force_authenticate(user)
            response = self.client.get(reverse('academy-event-list'))
            self.assertEqual(response.status_code, 200)
            rows = response.data['results'] if isinstance(response.data, dict) else response.data
            self.assertEqual([r['slug'] for r in rows], ['shared-expo'] if user == self.reader else [])
            if rows:
                self.assertEqual(rows[0]['kind'], 'external')
            self.assertEqual(self.upload('import-csv', [self.row()]).status_code, 403)
            self.assertEqual(self.client.post(self.base, self.row()).status_code, 403)
            self.assertEqual(self.client.patch(self.base+str(AcademyEvent.objects.first().pk)+'/', {'title':'Unauthorized'}).status_code, 403)

    def test_source_seed_is_complete_and_reruns_preserve_admin_edits(self):
        call_command('import_programme_events', stdout=io.StringIO())
        self.assertEqual(AcademyEvent.objects.count(), 53)
        self.assertEqual(AcademyEvent.objects.filter(kind='external').count(), 17)
        self.assertEqual(AcademyEvent.objects.filter(kind='internal').count(), 17)
        self.assertEqual(AcademyEvent.objects.filter(kind='milestone').count(), 19)
        event = AcademyEvent.objects.first()
        event.title = 'Admin edited title'
        event.save()
        call_command('import_programme_events', stdout=io.StringIO())
        event.refresh_from_db()
        self.assertEqual(event.title, 'Admin edited title')
        self.assertEqual(AcademyEvent.objects.count(), 53)
