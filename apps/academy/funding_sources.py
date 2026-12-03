"""Public funding feeds. All network endpoints are fixed, publisher-owned URLs."""
from dataclasses import dataclass
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from html import unescape
import hashlib
import re
from urllib.parse import urlsplit, quote
from xml.etree import ElementTree

import requests
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db import transaction, DatabaseError
from django.utils import timezone
from django.utils.html import strip_tags
from django.utils.text import slugify
from django.utils.dateparse import parse_datetime

from .models import FundingOpportunity, FundingSyncRun


AUDIENCES = [('university', 'Universities / researchers'), ('entrepreneur', 'Entrepreneurs / startups'), ('sme', 'SMEs / businesses'), ('nonprofit', 'Nonprofits'), ('individual', 'Individuals / students')]
ETENDERS_API_BASE = 'https://ocds-api.etenders.gov.za'
ETENDERS_DOCUMENTATION_URL = ETENDERS_API_BASE + '/index.html'
ETENDERS_RELEASES_URL = ETENDERS_API_BASE + '/api/OCDSReleases'


@dataclass(frozen=True)
class Source:
    key: str
    name: str
    url: str
    country: str
    access: str
    documentation_url: str = ''


SOURCES = {
    'etenders': Source('etenders', 'SA National Treasury eTenders', 'https://data.etenders.gov.za/', 'South Africa', 'Public OCDS API', ETENDERS_DOCUMENTATION_URL),
    'grants_gov': Source('grants_gov', 'Grants.gov', 'https://www.grants.gov/search-grants', 'United States', 'Public search and opportunity APIs'),
    'ukri': Source('ukri', 'UK Research and Innovation', 'https://www.ukri.org/opportunity/', 'United Kingdom', 'Public RSS funding feed'),
    'nrf': Source('nrf', 'National Research Foundation', 'https://www.nrf.ac.za/funding/', 'South Africa', 'Public WordPress open-call listings'),
    'world_bank': Source('world_bank', 'World Bank procurement notices', 'https://projects.worldbank.org/en/projects-operations/procurement', 'International', 'Public procurement API'),
    'ted': Source('ted', 'EU Tenders Electronic Daily', 'https://ted.europa.eu/', 'European Union', 'Public Search API'),
    'sa_programmes': Source('sa_programmes', 'South African funding programmes', 'https://www.sedfa.org.za/financial-support/', 'South Africa', 'Official programme pages'),
}


class SourceError(Exception):
    pass


class SourceBatch(list):
    """Records plus coverage information for a degraded publisher endpoint."""
    def __init__(self, rows, *, skipped=0, note=''):
        super().__init__(rows)
        self.skipped = skipped
        self.note = note


def public_request(method, url, **kwargs):
    try:
        response = requests.request(method, url, timeout=20, **kwargs)
        response.raise_for_status()
        if len(response.content) > 12*1024*1024:
            raise SourceError('The source response exceeded the import size limit.')
        return response
    except requests.Timeout as exc:
        raise SourceError('The public source timed out. Existing opportunities were retained.') from exc
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else 'unknown'
        raise SourceError(f'The public source returned HTTP {status}. Existing opportunities were retained.') from exc
    except requests.RequestException as exc:
        raise SourceError('The public source could not be reached. Existing opportunities were retained.') from exc


def json_request(method, url, **kwargs):
    try:
        return public_request(method, url, **kwargs).json()
    except ValueError as exc:
        raise SourceError('The source did not return valid JSON.') from exc


def text(value):
    return ' '.join(unescape(strip_tags(str(value or ''))).split())


def date_value(value):
    if not value:
        return None
    value = str(value).strip()
    for fmt in ('%Y-%m-%d', '%m/%d/%Y', '%d-%b-%Y', '%Y%m%d', '%d %B %Y'):
        try:
            return datetime.strptime(value[:10] if fmt == '%Y-%m-%d' else value, fmt).date()
        except ValueError:
            continue
    try:
        return parsedate_to_datetime(value).date()
    except (ValueError, TypeError):
        return None


def safe_url(value):
    value = str(value or '').strip()
    try:
        URLValidator(schemes=['http', 'https'])(value)
    except ValidationError:
        return ''
    return value if len(value) <= 2000 else ''


def audience_tags(value):
    value = text(value).lower()
    tags = []
    terms = {
        'university': ('universit', 'research organisation', 'research organization', 'researcher', 'higher education'),
        'entrepreneur': ('entrepreneur', 'startup', 'start-up', 'start up', 'spin-out', 'spin out'),
        'sme': ('small business', 'small and medium', 'small enterprise', 'smes', 'businesses', 'companies'),
        'nonprofit': ('nonprofit', 'non-profit', 'charit'),
        'individual': ('student', 'scholarship', 'bursary', 'individual', 'doctoral'),
    }
    for key, words in terms.items():
        if any(word in value for word in words):
            tags.append(key)
    return tags


def record(source, external_id, title, **values):
    return {'source_key': source.key, 'external_id': str(external_id)[:255],
            'title': text(title)[:220], 'provider': source.name, 'country': source.country,
            'source_url': source.url, 'source_status': 'unknown', **values}


def etenders(page, size, days):
    today = timezone.localdate()
    dates = {'dateFrom': (today-timedelta(days=days)).isoformat(), 'dateTo': today.isoformat()}
    try:
        releases = _etenders_page({'PageNumber': page, 'PageSize': size, **dates})
    except SourceError:
        if size == 1:
            raise
        # Treasury's documented batch endpoint intermittently returns HTTP 500
        # while the same date range works with PageSize=1. Preserve the logical
        # page offset: page 2 of size 10 maps to single-record pages 11–20.
        start = (page-1)*size+1
        jobs = [{'PageNumber': number, 'PageSize': 1, **dates} for number in range(start, start+size)]
        with ThreadPoolExecutor(max_workers=min(5, size)) as pool:
            results = list(pool.map(_etenders_single_page, jobs))
        releases = []
        failed = 0
        for result in results:
            if result is None:
                failed += 1
            else:
                releases.extend(result)
        if failed == size:
            raise SourceError('The eTenders batch and single-record requests failed. Existing opportunities were retained.')
        records = {}
        for row in _etender_records(releases):
            previous = records.get(row['external_id'])
            if previous is None or not previous['source_updated_at'] or (row['source_updated_at'] and row['source_updated_at'] >= previous['source_updated_at']):
                records[row['external_id']] = row
        return SourceBatch(records.values(), skipped=failed,
            note=f'eTenders used PageSize=1 fallback; {failed} single-record pages unavailable.')
    return SourceBatch(_etender_records(releases))


def _etenders_page(params):
    payload = json_request('GET', ETENDERS_RELEASES_URL, params=params)
    if not isinstance(payload, dict) or not isinstance(payload.get('releases'), list):
        raise SourceError('The eTenders response did not contain an OCDS release package.')
    return payload['releases']


def _etenders_single_page(params):
    try:
        return _etenders_page(params)
    except SourceError:
        return None


def _etender_records(releases):
    source = SOURCES['etenders']
    today = timezone.localdate()
    for release in releases:
        tender = release.get('tender') or {}
        if not tender.get('title') or not release.get('ocid'):
            continue
        status = tender.get('status') or ''
        if status not in ('', 'active', 'planned', 'planning', 'cancelled', 'withdrawn', 'complete', 'unsuccessful'):
            continue
        documents = tender.get('documents') or []
        links = [safe_url(item.get('url')) for item in documents]
        application = safe_url(tender.get('url')) or next((link for link in links if link), '')
        # Use publisher-supplied document links. /Home/Details?id=... is not a
        # supported public notice route on the current eTenders website.
        notice_url = ETENDERS_RELEASES_URL+'/release/'+quote(str(release['ocid']), safe='')
        periods = tender.get('tenderPeriod') or {}
        mapped_status = {'active': 'open', 'planned': 'upcoming', 'planning': 'upcoming', 'cancelled': 'withdrawn', 'withdrawn': 'withdrawn', 'complete': 'closed', 'unsuccessful': 'closed'}.get(status, 'unknown')
        if not status and (release.get('awards') or release.get('contracts')):
            mapped_status = 'closed'
        elif not status and date_value(periods.get('endDate')) and date_value(periods['endDate']) >= today:
            mapped_status = 'open'
        yield record(source, release['ocid'], tender['title'],
            provider=text((release.get('buyer') or {}).get('name'))[:220] or source.name,
            description=text(tender.get('description')), eligibility='Check the tender documents for supplier eligibility and submission requirements.',
            funding_type='tender', source_status=mapped_status,
            opens_on=date_value(periods.get('startDate')), closes_on=date_value(periods.get('endDate')),
            source_url=notice_url, application_url=application,
            source_updated_at=parse_datetime(release.get('date') or ''))


def grants_gov(page, size, days):
    source = SOURCES['grants_gov']
    payload = json_request('POST', 'https://api.grants.gov/v1/api/search2', json={
        'rows': size, 'startRecordNum': (page-1)*size, 'oppStatuses': 'posted', 'sortBy': 'openDate|desc'})
    if payload.get('errorcode', 0) != 0 or not isinstance(payload.get('data'), dict):
        raise SourceError('Grants.gov returned an unexpected search response.')
    for hit in payload['data'].get('oppHits', []):
        identifier = hit.get('id')
        if not identifier:
            continue
        # Detail data supplies actual eligibility, instrument and application URLs.
        try:
            details = json_request('POST', 'https://api.grants.gov/v1/api/fetchOpportunity', json={'opportunityId': int(identifier)})
        except SourceError:
            details = {}
        data = details.get('data') or {}
        synopsis = data.get('synopsis') or data.get('forecast') or {}
        types = synopsis.get('applicantTypes') or []
        eligibility = text('; '.join(item.get('description', '') for item in types)+' '+(synopsis.get('applicantEligibilityDesc') or ''))
        codes = {str(item.get('id')) for item in types}
        tags = []
        for tag, eligible in [('university', {'06', '20'}), ('sme', {'22', '23'}), ('entrepreneur', {'23'}), ('nonprofit', {'12', '13'}), ('individual', {'21'})]:
            if codes.intersection(eligible):
                tags.append(tag)
        instruments = synopsis.get('fundingInstruments') or []
        instrument_text = text(instruments).lower()
        kind = 'grant' if 'grant' in instrument_text else ('tender' if 'procurement' in instrument_text else 'unspecified')
        url = f'https://www.grants.gov/search-results-detail/{identifier}'
        yield record(source, identifier, hit.get('title'), provider=text(hit.get('agencyName') or hit.get('agency'))[:220] or source.name,
            description=text(synopsis.get('synopsisDesc') or synopsis.get('forecastDesc')), eligibility=eligibility or 'Review applicant eligibility on Grants.gov; foreign applicants are not automatically eligible.',
            audiences=tags, funding_type=kind,
            opens_on=date_value(hit.get('openDate')), closes_on=date_value(hit.get('closeDate')),
            application_url=url, source_url=url,
            source_status='upcoming' if hit.get('oppStatus') == 'forecasted' else 'open')


def ukri(page, size, days):
    source = SOURCES['ukri']
    response = public_request('GET', 'https://www.ukri.org/opportunity/feed/', params={'paged': page})
    try:
        root = ElementTree.fromstring(response.content)
    except ElementTree.ParseError as exc:
        raise SourceError('The UKRI RSS feed could not be parsed.') from exc
    for item in root.findall('./channel/item')[:size]:
        url = safe_url(item.findtext('link'))
        if not url:
            continue
        description = text(item.findtext('description'))
        kind = 'fellowship' if 'fellowship' in text(item.findtext('title')).lower() else 'unspecified'
        status, opens, closes = 'unknown', None, None
        try:
            detail_text = text(public_request('GET', url).text)
            match = re.search(r'Opportunity status:\s*(Open|Upcoming|Closed)', detail_text, re.I)
            if match:
                status = match.group(1).lower()
            match = re.search(r'Funding type:\s*(Grant|Fellowship|Loan)', detail_text, re.I)
            if match:
                kind = match.group(1).lower()
            match = re.search(r'Closing date:\s*(\d{1,2}\s+\w+\s+\d{4})', detail_text)
            if match:
                closes = date_value(match.group(1))
            match = re.search(r'Opening date:\s*(\d{1,2}\s+\w+\s+\d{4})', detail_text)
            if match:
                opens = date_value(match.group(1))
        except SourceError:
            pass
        yield record(source, item.findtext('guid') or url, item.findtext('title'), description=description,
            eligibility=description, audiences=audience_tags(description), funding_type=kind,
            source_url=url, application_url=url, source_status=status, opens_on=opens, closes_on=closes)


def nrf(page, size, days):
    source = SOURCES['nrf']
    categories = json_request('GET', 'https://www.nrf.ac.za/wp-json/wp/v2/categories', params={'search': 'open calls', 'per_page': 100})
    if not isinstance(categories, list) or not categories:
        raise SourceError('The NRF open-calls category was unavailable. Use the official funding directory.')
    category_ids = ','.join(str(category['id']) for category in categories if category.get('slug', '').startswith('open-calls'))
    if not category_ids:
        raise SourceError('No NRF open-call category was found.')
    posts = json_request('GET', 'https://www.nrf.ac.za/wp-json/wp/v2/posts', params={'categories': category_ids, 'per_page': min(size, 100), 'page': page})
    if not isinstance(posts, list):
        raise SourceError('The NRF returned an unexpected listing response.')
    for post in posts:
        title = text((post.get('title') or {}).get('rendered'))
        if any(word in title.lower() for word in ('outcome', 'successful proposals', 'evaluation and rating')):
            continue
        description = text((post.get('excerpt') or {}).get('rendered'))
        url = safe_url(post.get('link'))
        kind = 'scholarship' if any(word in title.lower() for word in ('student', 'scholarship', 'honours', 'bursar')) else 'grant'
        yield record(source, post['id'], title, description=description, eligibility=description,
            funding_type=kind, audiences=audience_tags(title+' '+description), application_url=url, source_url=url,
            source_updated_at=parse_datetime((post.get('modified_gmt') or '')+'Z'))


def world_bank(page, size, days):
    source = SOURCES['world_bank']
    payload = json_request('GET', 'https://search.worldbank.org/api/v2/procnotices', params={
        'format': 'json', 'rows': size, 'os': (page-1)*size, 'srt': 'noticedate', 'order': 'desc', 'notice_type_exact': 'Invitation for Bids'})
    notices = payload.get('procnotices') or []
    if isinstance(notices, dict):
        notices = list(notices.values())
    for notice in notices:
        kind = str(notice.get('notice_type') or '').lower()
        if not any(word in kind for word in ('invitation', 'expression', 'specific procurement', 'request')) or 'award' in kind:
            continue
        identifier = notice.get('id')
        if not identifier:
            continue
        url = f'https://projects.worldbank.org/en/projects-operations/procurement-detail/{quote(str(identifier), safe="")}'
        yield record(source, identifier, notice.get('bid_description') or notice.get('project_name'),
            country=text(notice.get('project_ctry_name'))[:100] or 'International',
            description=text(notice.get('notice_text')), eligibility='Check the procurement notice for eligible suppliers and the official submission procedure.',
            funding_type='tender', closes_on=date_value(notice.get('submission_date')),
            application_url=url, source_url=url)


def first_value(value):
    if isinstance(value, dict):
        return first_value(value.get('eng') or next(iter(value.values()), ''))
    if isinstance(value, list):
        return first_value(value[0]) if value else ''
    return value or ''


def sa_programmes(page, size, days):
    """Evergreen programme guides, explicitly not asserted to be open calls."""
    source = SOURCES['sa_programmes']
    programmes = [
        ('nyda-grants', 'NYDA Grant Programme', 'National Youth Development Agency', 'grant', 'https://www.nyda.gov.za/Products-Services/NYDA-Grant-Programme.html', 'Financial and business development support for young entrepreneurs establishing or growing a business.', ['entrepreneur', 'sme']),
        ('sedfa-finance', 'SEDFA financial support', 'Small Enterprise Development and Finance Agency', 'loan', 'https://www.sedfa.org.za/financial-support/', 'Direct lending and wholesale finance through partners for enterprise growth. Review the individual product terms.', ['entrepreneur', 'sme']),
        ('sedfa-youth', 'SEDFA Youth Challenge Fund', 'Small Enterprise Development and Finance Agency', 'other', 'https://www.sedfa.org.za/youth-challenge-fund/', 'Funding and development support for South African youth-owned startups and growing enterprises; review the blended-finance terms.', ['entrepreneur', 'sme']),
        ('tia-funding', 'TIA funding solutions', 'Technology Innovation Agency', 'other', 'https://www.tia.org.za/funding-solutions/', 'Funding routes for technology development and commercialisation. Review the current calls and programme requirements.', ['entrepreneur', 'university', 'sme']),
    ]
    for identifier, title, provider, kind, url, description, tags in programmes[(page-1)*size:page*size]:
        public_request('GET', url)
        yield record(source, identifier, title, provider=provider, funding_type=kind,
            source_url=url, application_url=url, description=description,
            eligibility='Programme guide. Check current application availability and full eligibility on the official page.', audiences=tags)


def ted(page, size, days):
    source = SOURCES['ted']
    since = (timezone.localdate()-timedelta(days=days)).strftime('%Y%m%d')
    payload = json_request('POST', 'https://api.ted.europa.eu/v3/notices/search', json={
        'query': f'publication-date>={since} AND notice-type=cn-standard', 'fields': ['publication-number', 'notice-title', 'publication-date', 'buyer-name', 'buyer-country', 'deadline-receipt-tender-date-lot'],
        'page': page, 'limit': min(size, 250)})
    if 'notices' not in payload:
        raise SourceError('TED returned an unexpected search response.')
    for notice in payload.get('notices') or []:
        identifier = first_value(notice.get('publication-number'))
        if not identifier:
            continue
        url = f'https://ted.europa.eu/en/notice/-/detail/{quote(str(identifier), safe="")}'
        yield record(source, identifier, first_value(notice.get('notice-title')) or f'TED notice {identifier}',
            provider=text(first_value(notice.get('buyer-name')))[:220] or source.name,
            country=text(first_value(notice.get('buyer-country')))[:100] or source.country,
            funding_type='tender', eligibility='Check the official notice for procurement stage, eligibility and submission requirements.',
            closes_on=date_value(first_value(notice.get('deadline-receipt-tender-date-lot'))), application_url=url, source_url=url)


ADAPTERS = {'etenders': etenders, 'grants_gov': grants_gov, 'ukri': ukri, 'nrf': nrf, 'world_bank': world_bank, 'ted': ted, 'sa_programmes': sa_programmes}


@transaction.atomic
def save_records(key, rows):
    imported, skipped = 0, 0
    for raw in rows:
        values = dict(raw)
        identifier = str(values.pop('external_id', '')).strip()
        if not identifier or not values.get('title'):
            skipped += 1
            continue
        values.pop('source_key', None)
        values['application_url'] = safe_url(values.get('application_url'))
        values['source_url'] = safe_url(values.get('source_url'))
        if not (values['application_url'] or values['source_url']):
            skipped += 1
            continue
        values.setdefault('audiences', [])
        values['last_seen_at'] = timezone.now()
        with transaction.atomic():
            existing = FundingOpportunity.objects.select_for_update().filter(source_key=key, external_id=identifier).first()
            incoming_date = values.get('source_updated_at')
            if existing and incoming_date and existing.source_updated_at and incoming_date < existing.source_updated_at:
                skipped += 1
                continue
            if existing:
                # Keep administrator moderation and slug stable across refreshes.
                for field, value in values.items():
                    setattr(existing, field, value)
                candidate = existing
            else:
                digest = hashlib.sha256((key+':'+identifier).encode()).hexdigest()[:18]
                candidate = FundingOpportunity(source_key=key, external_id=identifier,
                    slug=f'{key}-{slugify(values["title"])[:80]}-{digest}', is_published=True, **values)
            candidate.full_clean()
            candidate.save()
        imported += 1
    return imported, skipped


def sync_source(key, *, pages=1, page_size=25, days=30):
    if key not in SOURCES or not 1 <= pages <= 100 or not 1 <= page_size <= 100 or not 1 <= days <= 366:
        raise ValueError('Choose a known source, 1–100 pages, 1–100 records per page and a lookback of 1–366 days.')
    run = FundingSyncRun.objects.create(source_key=key)
    notes = []
    partial = False
    try:
        for page in range(1, pages+1):
            batch = ADAPTERS[key](page, page_size, days)
            rows = list(batch)
            imported, skipped = save_records(key, rows)
            run.imported += imported
            missing_pages = getattr(batch, 'skipped', 0)
            run.skipped += skipped + missing_pages
            partial = partial or bool(missing_pages)
            if note := getattr(batch, 'note', ''):
                if note not in notes:
                    notes.append(note)
        run.status = 'partial' if partial else 'success'
        run.message = f'{run.imported} records refreshed; {run.skipped} skipped. This refresh is limited to the requested pages.'
        if notes:
            run.message = (run.message+' '+' '.join(notes))[:500]
    except (SourceError, ValidationError, ValueError, KeyError, TypeError, DatabaseError) as exc:
        run.status = 'partial' if run.imported else 'failed'
        run.message = str(exc)[:500] if isinstance(exc, SourceError) else 'The source returned unsupported or invalid data. Existing opportunities were retained.'
    finally:
        run.finished_at = timezone.now()
        run.save(update_fields=['imported', 'skipped', 'status', 'message', 'finished_at'])
    return run
