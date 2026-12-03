"""Production security settings.

Select with DJANGO_SETTINGS_MODULE=jbs_crm.settings.production and terminate TLS
at a trusted reverse proxy that supplies X-Forwarded-Proto.
"""
from .base import *  # noqa: F401,F403
from django.core.exceptions import ImproperlyConfigured

if len(SECRET_KEY) < 50 or SECRET_KEY.startswith(('django-insecure-', 'replace-', 'generate-')):
    raise ImproperlyConfigured('Set a unique production SECRET_KEY of at least 50 characters.')

CSRF_TRUSTED_ORIGINS = env.list('CSRF_TRUSTED_ORIGINS', default=[PUBLIC_APP_URL] if PUBLIC_APP_URL else [])
MIDDLEWARE.insert(1, 'whitenoise.middleware.WhiteNoiseMiddleware')
STORAGES['staticfiles'] = {'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage'}

DEBUG = False
CORS_ALLOW_ALL_ORIGINS = False
SESSION_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SECURE = True
CSRF_COOKIE_SAMESITE = 'Lax'
SECURE_SSL_REDIRECT = True
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'

SESSION_COOKIE_AGE = 8 * 60 * 60
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
EMAIL_BACKEND = env('EMAIL_BACKEND', default='django.core.mail.backends.smtp.EmailBackend')
