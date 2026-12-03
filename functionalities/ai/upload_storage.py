"""Private, disk-backed queue inputs; never expose originals through MEDIA_URL."""
from pathlib import Path
from uuid import uuid4
from django.conf import settings
from django.core.files.storage import FileSystemStorage


def private_upload_storage():
    if getattr(settings, 'MEDIA_STORAGE', 'filesystem') == 's3':
        from django.core.files.storage import storages
        return storages['private_ai']
    return FileSystemStorage(location=Path(settings.BASE_DIR) / '.company-backups' / 'ai-uploads')


def upload_name(instance, filename):
    return f'{instance.company_id}/{uuid4().hex}{Path(filename).suffix.lower()}'
