import csv
import io
from datetime import timedelta
from unittest.mock import patch, Mock
import requests
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User
from apps.accounts.test_helpers import verified_user
from apps.companies.models import Company
from apps.companies.tenancy import company_context
from apps.academy.models import FundingOpportunity, FundingSyncRun
from apps.academy.funding_sources import (SOURCES, SourceError, record, save_records, sync_source,
    etenders, grants_gov, ukri, nrf, world_bank, ted, safe_url, date_value, public_request)
from apps.academy.funding_directory import funding_queryset
from apps.academy.funding_import import import_funding_csv, FUNDING_CSV_HEADERS


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class FundingSourcesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.company = Company.objects.create(name='Funding Platform', slug='funding-platform', is_original=True)
        cls.business = Company.objects.create(name='Funding SME', slug='funding-sme')
        with company_context(cls.company):
            cls.admin = verified_user(User.objects, username='funding-admin', role='admin')
            cls.reader = verified_user(User.objects, username='funding-reader', role='staff')
        with company_context(cls.business):
            cls.business_admin = verified_user(User.objects, username='funding-business', role='admin')

    def row(self, identifier='1', **kwargs):
        return record(SOURCES['etenders'], identifier, 'Source opportunity', application_url='https://www.etenders.gov.za/Home/Details?id=1', **kwargs)

    def test_upsert_is_idempotent_and_preserves_moderation(self):
        save_records('etenders', [self.row()])
        item = FundingOpportunity.objects.get()
        slug = item.slug
        item.is_published = False; item.save()
        updated = self.row(); updated['title'] = 'Updated title'
        save_records('etenders', [updated])
        item.refresh_from_db()
        self.assertEqual(FundingOpportunity.objects.count(), 1)
        self.assertEqual(item.slug, slug)
        self.assertEqual(item.title, 'Updated title')
        self.assertFalse(item.is_published)

    def test_old_revision_does_not_overwrite_new(self):
        now = timezone.now()
        save_records('etenders', [self.row(source_updated_at=now, source_status='withdrawn')])
        self.assertEqual(save_records('etenders', [self.row(source_updated_at=now-timedelta(days=1), source_status='open')]), (0, 1))
        self.assertEqual(FundingOpportunity.objects.get().source_status, 'withdrawn')

    def test_failure_retains_data_and_is_audited(self):
        save_records('etenders', [self.row()])
        with patch.dict('apps.academy.funding_sources.ADAPTERS', {'etenders': Mock(side_effect=SourceError('Source unavailable'))}):
            run = sync_source('etenders')
        self.assertEqual(run.status, 'failed')
        self.assertEqual(FundingOpportunity.objects.count(), 1)
        self.assertEqual(FundingSyncRun.objects.get().message, 'Source unavailable')

    def test_pagination_partial_failure(self):
        adapter = Mock(side_effect=[[self.row()], SourceError('Page unavailable')])
        with patch.dict('apps.academy.funding_sources.ADAPTERS', {'etenders': adapter}):
            run = sync_source('etenders', pages=2, page_size=5, days=7)
        self.assertEqual(run.status, 'partial')
        self.assertEqual(run.imported, 1)
        self.assertEqual(adapter.call_args_list[1].args, (2, 5, 7))

    def test_invalid_sources_and_limits(self):
        for key, kwargs in [('bad', {}), ('etenders', {'page_size': 0}), ('etenders', {'pages': 101})]:
            with self.assertRaises(ValueError): sync_source(key, **kwargs)

    def test_transport_timeout_reports_retained_data(self):
        with patch('apps.academy.funding_sources.requests.request', side_effect=requests.ReadTimeout):
            with self.assertRaisesMessage(SourceError, 'timed out'):
                public_request('GET', SOURCES['etenders'].url)

    def test_transport_http_failure_reports_safe_status(self):
        response = Mock(status_code=503)
        response.raise_for_status.side_effect = requests.HTTPError(response=response)
        with patch('apps.academy.funding_sources.requests.request', return_value=response):
            with self.assertRaisesMessage(SourceError, 'HTTP 503'):
                public_request('GET', SOURCES['etenders'].url)

    def test_invalid_row_rolls_back_the_whole_page(self):
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            save_records('etenders', [self.row('1'), self.row('2', funding_type='not-a-type')])
        self.assertEqual(FundingOpportunity.objects.count(), 0)

    def test_blank_etenders_status_dates_and_notice_link(self):
        tomorrow = timezone.localdate()+timedelta(days=1)
        payload = {'releases': [{'ocid': 'ocds-9t57fa-123', 'date': '2026-11-28T00:00:00Z', 'buyer': {'name': 'Public buyer'}, 'tender': {'id': '123', 'title': 'Tools', 'status': '', 'tenderPeriod': {'endDate': tomorrow.isoformat()}}}]}
        with patch('apps.academy.funding_sources.json_request', return_value=payload) as call:
            rows = list(etenders(1, 10, 7))
        self.assertEqual(rows[0]['source_status'], 'open')
        self.assertTrue(rows[0]['source_url'].endswith('/release/ocds-9t57fa-123'))
        self.assertEqual(rows[0]['application_url'], '')
        self.assertIn('dateFrom', call.call_args.kwargs['params'])
        self.assertEqual(rows[0]['funding_type'], 'tender')

    def tender_payload(self, identifier, **values):
        release = {'ocid': f'ocds-9t57fa-{identifier}', 'date': '2026-11-28T00:00:00Z',
            'tender': {'id': str(identifier), 'title': f'Tender {identifier}', 'status': 'active',
                       'documents': [{'url': f'https://www.etenders.gov.za/home/Download?blobName={identifier}.pdf'}]}}
        release.update(values)
        return {'releases': [release]}

    def test_etenders_uses_document_urls_supplied_by_treasury(self):
        with patch('apps.academy.funding_sources.json_request', return_value=self.tender_payload(123)):
            rows = etenders(1, 10, 7)
        self.assertEqual(rows[0]['application_url'], 'https://www.etenders.gov.za/home/Download?blobName=123.pdf')
        self.assertNotIn('/Home/Details', rows[0]['source_url'])

    def test_etenders_fallback_preserves_logical_page_offset(self):
        seen = []
        def fetch(method, url, *, params):
            if params['PageSize'] != 1:
                raise SourceError('Batch HTTP 500')
            seen.append(params['PageNumber'])
            return self.tender_payload(params['PageNumber'])
        with patch('apps.academy.funding_sources.json_request', side_effect=fetch):
            rows = etenders(2, 3, 7)
        self.assertEqual(sorted(seen), [4, 5, 6])
        self.assertEqual([row['external_id'] for row in rows], ['ocds-9t57fa-4', 'ocds-9t57fa-5', 'ocds-9t57fa-6'])
        self.assertEqual(rows.skipped, 0)
        self.assertIn('PageSize=1', rows.note)

    def test_etenders_fallback_deduplicates_and_audits_unavailable_pages(self):
        def fetch(method, url, *, params):
            if params['PageSize'] != 1 or params['PageNumber'] == 3:
                raise SourceError('Unavailable page')
            return self.tender_payload(123)
        with patch('apps.academy.funding_sources.json_request', side_effect=fetch):
            run = sync_source('etenders', page_size=3)
        self.assertEqual(run.status, 'partial')
        self.assertEqual(run.imported, 1)
        self.assertEqual(run.skipped, 1)
        self.assertEqual(FundingOpportunity.objects.count(), 1)
        self.assertIn('PageSize=1 fallback', run.message)

    def test_etenders_all_single_pages_failed_is_not_success(self):
        with patch('apps.academy.funding_sources.json_request', side_effect=SourceError('Outage')):
            with self.assertRaisesMessage(SourceError, 'batch and single-record requests failed'):
                etenders(1, 2, 7)

    def test_etenders_single_page_failure_does_not_recurse(self):
        with patch('apps.academy.funding_sources.json_request', side_effect=SourceError('Outage')) as fetch:
            with self.assertRaises(SourceError):
                etenders(1, 1, 7)
        fetch.assert_called_once()

    def test_etenders_fallback_retains_latest_duplicate_revision(self):
        def fetch(method, url, *, params):
            if params['PageSize'] != 1:
                raise SourceError('Batch HTTP 500')
            return self.tender_payload(123, date=f'2026-11-{26+params["PageNumber"]:02d}T00:00:00Z')
        with patch('apps.academy.funding_sources.json_request', side_effect=fetch):
            rows = etenders(1, 2, 7)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['source_updated_at'].day, 28)

    def test_grants_eligibility_uses_codes_not_exclusion_text(self):
        search = {'data': {'oppHits': [{'id': '123', 'title': 'Research', 'agency': 'Agency', 'oppStatus': 'posted'}]}}
        details = {'data': {'synopsis': {'applicantTypes': [{'id': '12', 'description': 'Nonprofits other than institutions of higher education'}], 'fundingInstruments': [{'id': 'G', 'description': 'Grant'}]}}}
        with patch('apps.academy.funding_sources.json_request', side_effect=[search, details]): rows = list(grants_gov(1, 10, 30))
        self.assertEqual(rows[0]['audiences'], ['nonprofit'])
        self.assertEqual(rows[0]['funding_type'], 'grant')
        self.assertEqual(rows[0]['provider'], 'Agency')

    def test_grants_missing_detail_keeps_summary(self):
        search = {'data': {'oppHits': [{'id': '123', 'title': 'Grant', 'oppStatus': 'posted'}]}}
        with patch('apps.academy.funding_sources.json_request', side_effect=[search, SourceError('No detail')]): rows = list(grants_gov(1, 1, 30))
        self.assertEqual(rows[0]['funding_type'], 'unspecified')
        self.assertEqual(rows[0]['audiences'], [])

    def test_ukri_feed_and_detail(self):
        rss = b'<rss><channel><item><title>Research</title><link>https://www.ukri.org/opportunity/test/</link><guid>ukri-1</guid><description>Universities and SMEs</description></item></channel></rss>'
        detail = 'Opportunity status: Open Funding type: Grant Opening date: 10 November 2026 Closing date: 20 January 2027'
        with patch('apps.academy.funding_sources.public_request', side_effect=[Mock(content=rss), Mock(text=detail)]): rows = list(ukri(1, 10, 30))
        self.assertEqual(rows[0]['closes_on'].isoformat(), '2027-01-20')
        self.assertEqual(rows[0]['source_status'], 'open')
        self.assertIn('university', rows[0]['audiences'])

    def test_world_bank_skips_awards(self):
        payload = {'procnotices': [{'id': 'A', 'notice_type': 'Contract Award'}, {'id': 'B', 'notice_type': 'Invitation for Bids', 'bid_description': 'Equipment', 'project_ctry_name': 'Kenya'}]}
        with patch('apps.academy.funding_sources.json_request', return_value=payload): rows = list(world_bank(1, 10, 30))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['external_id'], 'B')
        self.assertEqual(rows[0]['country'], 'Kenya')

    def test_ted_multilingual_title_competition_query(self):
        payload = {'notices': [{'publication-number': '123-2026', 'notice-title': {'eng': 'Equipment supply'}, 'buyer-country': ['DEU']}]}
        with patch('apps.academy.funding_sources.json_request', return_value=payload) as call: rows = list(ted(1, 10, 30))
        self.assertEqual(rows[0]['title'], 'Equipment supply')
        self.assertIn('cn-standard', call.call_args.kwargs['json']['query'])

    def test_nrf_student_and_research_categories(self):
        data = [[{'id': 1, 'slug': 'open-calls'}, {'id': 2, 'slug': 'open-calls-students'}], [{'id': 123, 'title': {'rendered': 'Student scholarships'}, 'excerpt': {'rendered': 'Student funding'}, 'link': 'https://www.nrf.ac.za/funding/example/', 'modified_gmt': '2026-11-28T00:00:00'}]]
        with patch('apps.academy.funding_sources.json_request', side_effect=data) as call: rows = list(nrf(1, 10, 30))
        self.assertEqual(call.call_args.kwargs['params']['categories'], '1,2')
        self.assertEqual(rows[0]['funding_type'], 'scholarship')
        self.assertEqual(rows[0]['source_status'], 'unknown')

    def test_filters_country_type_audience_and_deadlines(self):
        today = timezone.localdate()
        save_records('etenders', [self.row('1', funding_type='grant', audiences=['university'], closes_on=today+timedelta(days=1), source_status='open'), self.row('2', country='Kenya', funding_type='tender', closes_on=today-timedelta(days=1), source_status='open')])
        self.assertEqual(funding_queryset({'country': 'South Africa', 'type': 'grant', 'audience': 'university', 'status': 'open'}).count(), 1)
        self.assertEqual(funding_queryset({}).count(), 1)
        self.assertEqual(funding_queryset({'status': 'closed'}).count(), 1)
        self.assertEqual(funding_queryset({'status': 'all'}).count(), 2)

    def test_missing_deadlines_and_future_opening(self):
        save_records('etenders', [self.row('1'), self.row('2', opens_on=timezone.localdate()+timedelta(days=1), source_status='open')])
        self.assertEqual(funding_queryset({'status': 'unknown'}).count(), 1)
        self.assertEqual(funding_queryset({'status': 'upcoming'}).count(), 1)
        self.assertEqual(funding_queryset({'status': 'open'}).count(), 0)

    def test_url_and_date_validation(self):
        self.assertEqual(safe_url('javascript:alert(1)'), '')
        self.assertEqual(safe_url('file:///etc/passwd'), '')
        self.assertIsNone(date_value('Not given'))
        self.assertEqual(date_value('01/20/2027').isoformat(), '2027-01-20')

    def test_extended_csv(self):
        out = io.StringIO(); writer = csv.writer(out)
        writer.writerow(FUNDING_CSV_HEADERS)
        writer.writerow(['test-grant', 'Test grant', 'Agency', '', '', '', '', '', 'https://example.com/apply', '', 'true', 'South Africa', 'grant', 'university|entrepreneur', 'https://example.com/', 'unknown'])
        result = import_funding_csv(SimpleUploadedFile('funds.csv', out.getvalue().encode()), commit=True)
        self.assertTrue(result.is_valid, result.errors)
        self.assertEqual(FundingOpportunity.objects.get().audiences, ['university', 'entrepreneur'])

    def test_directory_filters_links_and_admin_controls(self):
        save_records('etenders', [self.row(funding_type='tender')])
        for user in (self.reader, self.admin, self.business_admin):
            self.client.force_login(user)
            response = self.client.get(reverse('academy:funding_directory'))
            self.assertContains(response, 'Opportunity country')
            self.assertContains(response, 'View notice &amp; apply')
            self.assertEqual('Refresh source' in response.content.decode(), user.pk == self.admin.pk)

    def test_nonplatform_users_cannot_import(self):
        for user in (self.reader, self.business_admin):
            self.client.force_login(user)
            self.assertEqual(self.client.post(reverse('academy:funding_directory'), {'action': 'refresh', 'source': 'etenders', 'page_size': 1}).status_code, 403)
        self.assertEqual(FundingSyncRun.objects.count(), 0)

    def test_table_preserves_filters_and_pagination_without_exposing_unpublished(self):
        from urllib.parse import parse_qs
        rows = [self.row(str(index), funding_type='tender', country='South Africa') for index in range(26)]
        save_records('etenders', rows)
        hidden = FundingOpportunity.objects.first()
        hidden.is_published = False
        hidden.title = 'Hidden tender'
        hidden.save()
        save_records('etenders', [self.row('grant', funding_type='grant', country='Kenya')])
        self.client.force_login(self.business_admin)
        params = {'view': 'table', 'type': 'tender', 'country': 'South Africa', 'q': 'Source', 'page': 2}
        response = self.client.get(reverse('academy:funding_directory'), params)
        self.assertContains(response, 'funding-table-wrap')
        self.assertContains(response, 'View details')
        self.assertContains(response, 'Source reference:')
        self.assertNotContains(response, 'Hidden tender')
        self.assertEqual(response.context['page'].paginator.count, 25)
        query = parse_qs(response.context['pagination_query'])
        self.assertEqual(query['view'], ['table'])
        self.assertEqual(query['type'], ['tender'])
        self.assertEqual(query['country'], ['South Africa'])
        self.assertNotIn('page', query)
        tiles = parse_qs(response.context['tile_query'])
        self.assertEqual(tiles['view'], ['tiles'])
        self.assertEqual(tiles['q'], ['Source'])
        params['view'] = 'unexpected'
        response = self.client.get(reverse('academy:funding_directory'), params)
        self.assertEqual(response.context['view_mode'], 'auto')
        self.assertContains(response, 'funding-grid')

    def test_admin_refresh_and_api_filters(self):
        self.client.force_login(self.admin)
        with patch('apps.academy.funding_views.sync_source', return_value=Mock(status='success', message='Imported')):
            self.assertEqual(self.client.post(reverse('academy:funding_directory'), {'action': 'refresh', 'source': 'etenders', 'page_size': 1}).status_code, 302)
        save_records('etenders', [self.row(country='Kenya', funding_type='grant')])
        response = self.client.get('/api/v1/academy/funding/?country=Kenya&type=grant')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['count'], 1)
