"""Import the supplied programme without replacing administrator edits on reruns."""
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.text import slugify

from apps.academy.management_serializers import AcademyEventManagementSerializer
from apps.academy.models import AcademyEvent, EventCategory


class Command(BaseCommand):
    help = 'Load the supplied 2027 shared event directory (safe to rerun).'

    def handle(self, *args, **options):
        source = Path(__file__).resolve().parents[2] / 'data' / 'programme_events_2027.json'
        rows = json.loads(source.read_text(encoding='utf-8'))
        count = 0
        with transaction.atomic():
            for values in rows:
                slug = ('programme-2027-' + slugify(values['title']))[:140]
                if AcademyEvent.objects.filter(slug=slug).exists():
                    continue
                category, _ = EventCategory.objects.get_or_create(
                    slug=values['kind'], defaults={'name': dict(AcademyEvent.Kind.choices)[values['kind']]})
                serializer = AcademyEventManagementSerializer(data={**values, 'slug': slug, 'category': category.pk})
                if not serializer.is_valid():
                    raise CommandError(f"{values['title']}: {serializer.errors}")
                serializer.save()
                count += 1
        self.stdout.write(self.style.SUCCESS(f'Imported {count} events; skipped {len(rows)-count} existing records.'))
