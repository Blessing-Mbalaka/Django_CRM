"""Export shared SQLite catalogue content and import it into Django's configured DB.

Ordinary users, companies, credentials, sessions and business activity are never
exported or imported. IDs are remapped through stable catalogue keys. By default
imports validate inside a transaction and roll back; --apply commits the import.
"""
import argparse
from datetime import datetime, timezone as dt_timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys

FORMAT = 'sme-public-catalog-v1'
SPECS = [
    ('academy.learningpath', ('slug',)),
    ('academy.coursecategory', ('slug',)),
    ('academy.courselevel', ('slug',)),
    ('academy.course', ('slug',)),
    ('academy.coursemodule', ('course', 'position')),
    ('academy.academyresourcecategory', ('slug',)),
    ('academy.academyresource', ('slug',)),
    ('academy.diagnosticcategory', ('slug',)),
    ('academy.diagnostic', ('slug',)),
    ('academy.diagnosticquestion', ('diagnostic', 'position')),
    ('academy.diagnosticoption', ('question', 'position')),
    ('academy.diagnosticrecommendation', ('diagnostic', 'category', 'course', 'position')),
    ('academy.opportunitycategory', ('slug',)),
    ('academy.fundingopportunity', ('slug',)),
    ('academy.eventcategory', ('slug',)),
    ('academy.academyevent', ('slug',)),
    ('academy.forumcategory', ('slug',)),
    ('academy.mentormatchingweights', ('id',)),
    ('ai.compliancerule', ('code',)),
    ('find_smes.businesslisting', ('source_key',)),
]
LABELS = {label for label, _ in SPECS}
TEST_SLUG = re.compile(r'^(?:uat|demo|test|system-uat)(?:[-_.]|$)', re.I)


def setup():
    # The deployed container already supplies production settings. Locally use
    # the project's development settings solely for model metadata / test DBs.
    root = Path(__file__).resolve().parents[1]
    if (root / 'manage.py').is_file():
        sys.path.insert(0, str(root))
    else:
        sys.path.insert(0, str(Path.cwd()))
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'jbs_crm.settings.development')
    import django
    django.setup()


def model_for(label):
    from django.apps import apps
    if label not in LABELS:
        raise ValueError('Model is not part of the public catalogue: ' + label)
    return apps.get_model(label)


def content_fields(model):
    result = []
    for field in model._meta.concrete_fields:
        if field.primary_key and model._meta.label_lower != 'academy.mentormatchingweights':
            continue
        if getattr(field, 'auto_now', False) or getattr(field, 'auto_now_add', False):
            continue
        if field.name in {'company', 'uploaded_by'}:
            continue
        if field.is_relation and field.remote_field.model._meta.label_lower not in LABELS:
            raise ValueError('Unexpected private relationship: ' + model._meta.label + '.' + field.name)
        result.append(field)
    return result


def digest(payload):
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode()).hexdigest()


def export_catalog(sqlite_path, destination):
    from django.db import models
    from django.utils.dateparse import parse_datetime
    path = Path(sqlite_path).resolve(strict=True)
    connection = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute('BEGIN')
    selected = {}
    tables = []
    excluded = {}
    try:
        for label, keys in SPECS:
            model = model_for(label)
            fields = content_fields(model)
            rows = connection.execute('SELECT * FROM "' + model._meta.db_table + '" ORDER BY "id"').fetchall()
            accepted = []
            rejected = 0
            for source in rows:
                if 'slug' in source.keys() and TEST_SLUG.match(source['slug'] or ''):
                    rejected += 1
                    continue
                if label == 'find_smes.businesslisting' and (
                        source['company_id'] is not None or source['entry_type'] == 'registration'):
                    rejected += 1
                    continue
                if any(field.is_relation and source[field.column] is not None and
                       source[field.column] not in selected.get(field.remote_field.model._meta.label_lower, set())
                       for field in fields):
                    rejected += 1
                    continue
                values = {}
                for field in fields:
                    value = source[field.column]
                    if isinstance(field, models.JSONField) and isinstance(value, str):
                        value = json.loads(value)
                    elif isinstance(field, models.BooleanField) and value is not None:
                        value = bool(value)
                    elif isinstance(field, models.DateTimeField) and value:
                        value = parse_datetime(value)
                        if value is None:
                            raise ValueError('Invalid source timestamp in ' + label + '.' + field.name)
                        if value.tzinfo is None:
                            value = value.replace(tzinfo=dt_timezone.utc)
                        value = value.isoformat()
                    if isinstance(field, models.FileField) and value:
                        raise ValueError('A catalogue file needs a separate media transfer: ' + str(value))
                    values[field.name] = value
                accepted.append({'source_id': source['id'], 'fields': values})
            selected[label] = {row['source_id'] for row in accepted}
            tables.append({'model': label, 'rows': accepted})
            excluded[label] = rejected
        mentor_count = connection.execute('SELECT count(*) FROM academy_mentorprofile').fetchone()[0]
        test_mentor_count = connection.execute("""SELECT count(*) FROM academy_mentorprofile m
            JOIN accounts_user u ON u.id=m.user_id
            WHERE lower(u.email) LIKE '%.test' OR lower(u.username) LIKE 'uat.%'
               OR lower(u.username) LIKE 'demo.%'""").fetchone()[0]
    finally:
        connection.rollback()
        connection.close()
    payload = {'format': FORMAT, 'tables': tables}
    bundle = {
        'generated_at': datetime.now(dt_timezone.utc).isoformat(),
        'payload_sha256': digest(payload),
        'payload': payload,
        'excluded_test_or_private_rows': excluded,
        'mentor_profiles_excluded': mentor_count,
        'test_mentor_profiles_excluded': test_mentor_count,
        'users_exported': 0,
        'files_exported': 0,
    }
    target = Path(destination)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + '.tmp')
    temporary.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(target)
    return bundle


def read_bundle(path):
    source = Path(path)
    if source.stat().st_size > 100 * 1024 * 1024:
        raise ValueError('Catalogue bundle exceeds 100 MB.')
    bundle = json.loads(source.read_text(encoding='utf-8'))
    payload = bundle['payload']
    if payload.get('format') != FORMAT or digest(payload) != bundle.get('payload_sha256'):
        raise ValueError('Unexpected catalogue format or checksum mismatch.')
    if [table['model'] for table in payload['tables']] != [label for label, _ in SPECS]:
        raise ValueError('The bundle must contain exactly the approved catalogue models in order.')
    if sum(len(table['rows']) for table in payload['tables']) > 100000:
        raise ValueError('Catalogue exceeds 100,000 rows.')
    return bundle


def row_key(values, fields):
    return tuple(values[name] for name in fields)


def import_catalog(bundle, apply=False):
    from django.db import transaction
    from django.db import models
    payload = bundle['payload']
    if payload.get('format') != FORMAT or digest(payload) != bundle.get('payload_sha256'):
        raise ValueError('Catalogue checksum verification failed.')
    if [table['model'] for table in payload['tables']] != [label for label, _ in SPECS]:
        raise ValueError('Only the approved public catalogue models may be imported.')
    mappings = {}
    summary = {}
    with transaction.atomic():
        for (label, keys), table in zip(SPECS, payload['tables']):
            model = model_for(label)
            fields = content_fields(model)
            expected = {field.name for field in fields}
            queryset = model._default_manager.all()
            if label == 'find_smes.businesslisting':
                queryset = queryset.filter(company_id__isnull=True).exclude(entry_type='registration')
            existing = {}
            for obj in queryset:
                values = {field.name: getattr(obj, field.attname) for field in fields}
                key = row_key(values, keys)
                if key in existing:
                    raise ValueError('Duplicate destination catalogue identity in ' + label)
                existing[key] = obj
            pending = []
            source_for_key = {}
            mapping = {}
            source_ids = set()
            skipped = 0
            for row in table['rows']:
                source_id = row['source_id']
                if not isinstance(source_id, int) or isinstance(source_id, bool) or source_id <= 0 or source_id in source_ids:
                    raise ValueError('Invalid or repeated source ID in ' + label)
                source_ids.add(source_id)
                if set(row['fields']) != expected:
                    raise ValueError('Fields do not match the approved schema for ' + label)
                values = {}
                for field in fields:
                    value = row['fields'][field.name]
                    if field.is_relation:
                        related = field.remote_field.model._meta.label_lower
                        if value is not None:
                            if value not in mappings.get(related, {}):
                                raise ValueError('Missing catalogue parent in ' + label + '.' + field.name)
                            value = mappings[related][value]
                        elif not field.null:
                            raise ValueError('Required catalogue parent is missing in ' + label)
                    else:
                        # JSON defaults such as parameters={} are valid stored
                        # values even when form-level blank=False rejects them.
                        if (isinstance(field, models.JSONField) and field.has_default()
                                and value in field.empty_values and value == field.get_default()):
                            json.dumps(value, cls=field.encoder)
                            field.run_validators(value)
                        else:
                            try:
                                value = field.clean(value, None)
                            except Exception as exc:
                                raise ValueError(f'{label} source {source_id}, field {field.name}: {exc}') from exc
                        if isinstance(field, models.FileField) and value:
                            raise ValueError('External file transfer required before importing file references.')
                    values[field.name] = value
                if label == 'find_smes.businesslisting':
                    if not values['source_key'] or values['entry_type'] == 'registration':
                        raise ValueError('Only shared directory records with stable source keys are allowed.')
                    if not (-90 <= values['latitude'] <= 90 and -180 <= values['longitude'] <= 180):
                        raise ValueError('Directory coordinates are out of range.')
                key = row_key(values, keys)
                if key in source_for_key:
                    raise ValueError('Repeated stable catalogue key in ' + label)
                source_for_key[key] = source_id
                if key in existing:
                    mapping[source_id] = existing[key].pk
                    skipped += 1
                    continue
                data = {field.attname: values[field.name] for field in fields}
                if label == 'find_smes.businesslisting':
                    data.update(company_id=None, uploaded_by_id=None)
                obj = model(**data)
                # Model-specific content checks (e.g. quizzes) without trusting
                # source database IDs or validating foreign keys per row.
                obj.clean()
                pending.append((key, obj))
            if pending:
                model._default_manager.bulk_create([obj for _, obj in pending], batch_size=500)
                for key, obj in pending:
                    if obj.pk is None:
                        raise ValueError('Database did not return new catalogue IDs for ' + label)
                    mapping[source_for_key[key]] = obj.pk
            mappings[label] = mapping
            summary[label] = {'created': len(pending), 'kept_existing': skipped, 'source_rows': len(table['rows'])}
        if not apply:
            transaction.set_rollback(True)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    export = sub.add_parser('export')
    export.add_argument('--sqlite', required=True)
    export.add_argument('--output', required=True)
    incoming = sub.add_parser('import')
    incoming.add_argument('--file', required=True)
    incoming.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    setup()
    if args.action == 'export':
        bundle = export_catalog(args.sqlite, args.output)
        for table in bundle['payload']['tables']:
            print(table['model'] + ': ' + str(len(table['rows'])))
        print('Exported zero user accounts. Mentor profiles excluded:', bundle['mentor_profiles_excluded'])
        print('Catalogue:', Path(args.output).resolve())
        print('SHA256:', bundle['payload_sha256'])
    else:
        bundle = read_bundle(args.file)
        summary = import_catalog(bundle, apply=args.apply)
        print(json.dumps(summary, indent=2))
        print('COMMITTED.' if args.apply else 'VALIDATED AND ROLLED BACK. Use --apply to commit.')
        print('Existing catalogue rows preserved. No ordinary users or business records imported.')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('Catalogue transfer stopped: ' + str(exc), file=sys.stderr)
        sys.exit(1)
