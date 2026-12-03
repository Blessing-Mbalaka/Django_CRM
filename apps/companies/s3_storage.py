"""Private Garage objects, exposed only through permission-checked app routes."""
from urllib.parse import quote

from django.conf import settings
from storages.backends.s3 import S3Storage

from .tenancy import current_company_id


class CompanyS3Storage(S3Storage):
    def save(self, name, content, max_length=None):
        company_id = current_company_id()
        prefix = f'companies/{company_id}/'
        if company_id and not name.startswith(prefix):
            name = prefix + name
        return super().save(name, content, max_length=max_length)

    def url(self, name, parameters=None, expire=None, http_method=None):
        return settings.MEDIA_URL.rstrip('/') + '/' + quote(name, safe='/')


class PrivateS3Storage(S3Storage):
    def url(self, name, **kwargs):
        raise ValueError('Private AI files must be downloaded through the authorised source API.')
