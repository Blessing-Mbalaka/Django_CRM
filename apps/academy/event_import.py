"""Validated, atomic event directory imports. Existing slugs are updated."""
import csv
import io
from dataclasses import dataclass, field

from django.db import transaction

from .models import AcademyEvent, EventCategory


EVENT_DETAIL_FIELDS = [
    'kind', 'all_day', 'event_type', 'city_area', 'full_address',
    'relevant_sectors', 'recommended_stage', 'recommended_participation',
    'organiser', 'contact_person', 'contact_email', 'phone',
    'registration_deadline', 'date_venue_status', 'priority',
    'selection_notes', 'official_urls', 'source_reference',
]
EVENT_CSV_HEADERS = [
    'slug', 'title', 'category', 'description', 'starts_at', 'ends_at',
    'capacity', 'venue', 'meeting_url', 'registration_url', 'is_published',
] + EVENT_DETAIL_FIELDS


@dataclass
class EventImportResult:
    rows: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    imported: int = 0

    @property
    def is_valid(self):
        return not self.errors


def import_events_csv(upload, commit=False, company_id=None):
    from apps.companies.tenancy import owned_company_id
    company_id = company_id or owned_company_id()
    from .management_serializers import AcademyEventManagementSerializer

    result = EventImportResult()
    if getattr(upload, 'size', 0) > 5 * 1024 * 1024:
        result.errors.append({'row': 1, 'error': 'CSV must be at most 5 MB.'})
        return result
    try:
        reader = csv.DictReader(io.StringIO(upload.read().decode('utf-8-sig')))
    except (UnicodeDecodeError, AttributeError):
        result.errors.append({'row': 1, 'error': 'Upload a UTF-8 CSV file.'})
        return result
    if reader.fieldnames != EVENT_CSV_HEADERS:
        result.errors.append({'row': 1, 'error': 'CSV headers must match the template.'})
        return result
    categories = {c.slug: c.pk for c in EventCategory.objects.filter(is_active=True)}
    seen, pending = set(), []
    try:
        for number, raw in enumerate(reader, 2):
            if number > 5001:
                result.errors.append({'row': number, 'error': 'Maximum 5000 events per upload.'})
                break
            if None in raw or any(v is None for v in raw.values()):
                result.errors.append({'row': number, 'error': 'Row has the wrong number of columns.'})
                continue
            values = {key: value.strip() for key, value in raw.items()}
            if values['slug'] in seen:
                result.errors.append({'row': number, 'error': 'Duplicate slug in CSV.'})
                continue
            seen.add(values['slug'])
            if values['category'] and values['category'] not in categories:
                result.errors.append({'row': number, 'error': 'Unknown active category slug.'})
                continue
            values['category'] = categories.get(values['category'])
            for key in ('ends_at', 'capacity'):
                values[key] = values[key] or None
            values['kind'] = values['kind'] or 'external'
            for key in ('all_day', 'is_published'):
                values[key] = values[key] or 'false'
            instance = AcademyEvent.objects.filter(company_id=company_id, slug=values['slug']).first()
            serializer = AcademyEventManagementSerializer(instance, data=values)
            if not serializer.is_valid():
                result.errors.append({'row': number, 'error': serializer.errors})
                continue
            pending.append(serializer)
            result.rows.append({'slug': values['slug'], 'title': values['title'], 'action': 'Update' if instance else 'Create'})
    except csv.Error as error:
        result.errors.append({'row': reader.line_num, 'error': str(error)})
    if not pending and not result.errors:
        result.errors.append({'row': 2, 'error': 'Add at least one event.'})
    if commit and result.is_valid:
        with transaction.atomic():
            for serializer in pending:
                serializer.save(company_id=company_id)
        result.imported = len(pending)
    return result
