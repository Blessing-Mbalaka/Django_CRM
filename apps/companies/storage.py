import posixpath
from pathlib import Path

from django.conf import settings
from django.core.files.storage import FileSystemStorage, default_storage
from django.http import Http404, FileResponse
import mimetypes

from .tenancy import current_company_id


class CompanyFileStorage(FileSystemStorage):
    def save(self, name, content, max_length=None):
        company_id = current_company_id()
        if company_id:
            prefix = f'companies/{company_id}/'
            if not name.startswith(prefix):
                name = prefix + name
        return super().save(name, content, max_length=max_length)


def company_media(request, path):
    if not request.user.is_authenticated:
        raise Http404
    path = posixpath.normpath(path.replace('\\', '/')).lstrip('/')
    if path == '_private' or path.startswith('_private/'):
        raise Http404  # Private AI objects require the source/job API, even for the platform company.
    company = request.company
    # Direct media URLs must retain the same object and tool checks as downloads.
    from apps.accounts.access_policy import can_access_app
    from apps.tasks.models import TaskAttachment
    from functionalities.tasks.queries import accessible_tasks
    attachment = TaskAttachment.objects.filter(file=path).first()
    if attachment and (not can_access_app(request.user, 'tasks') or not accessible_tasks(request.user).filter(pk=attachment.task_id).exists()):
        raise Http404
    from apps.documents.models import DocumentVersion
    version = DocumentVersion.objects.filter(file=path).select_related('document__library').first()
    if version and (not can_access_app(request.user, 'documents') or version.document.deleted_at
                    or version.document.library.owner_id != request.user.pk):
        raise Http404
    allowed = path.startswith(f'companies/{company.pk}/')
    if company.is_original and not path.startswith('companies/'):
        allowed = True  # Preserve access to legacy uploads for their original owner.
    if not allowed:
        from apps.academy.models import AcademyResource
        allowed = AcademyResource.objects.filter(resource_file=path, is_published=True).exists()
    if not allowed or '..' in Path(path).parts:
        raise Http404
    try:
        file = default_storage.open(path, 'rb')
    except (FileNotFoundError, OSError):
        raise Http404
    content_type = mimetypes.guess_type(path)[0] or 'application/octet-stream'
    inline = content_type in ('image/png', 'image/jpeg', 'image/webp', 'image/gif', 'application/pdf', 'text/plain')
    response = FileResponse(file, content_type=content_type, as_attachment=not inline, filename=Path(path).name)
    response['Cache-Control'] = 'private, no-store'
    return response
