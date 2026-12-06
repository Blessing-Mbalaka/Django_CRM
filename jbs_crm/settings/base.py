"""
JBS CRM — Base Settings
University of Johannesburg | Business School
Phase 1: SQLite + Django REST Framework
"""

from pathlib import Path
import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent

# Read .env from project root
env = environ.Env(
    DEBUG=(bool, False),
    ALLOWED_HOSTS=(list, ['localhost', '127.0.0.1']),
    CORS_ALLOW_ALL_ORIGINS=(bool, False),
)
environ.Env.read_env(BASE_DIR / '.env')

SECRET_KEY = env('SECRET_KEY')
DEBUG = env('DEBUG')
ALLOWED_HOSTS = env('ALLOWED_HOSTS')

# ---------------------------------------------------------------------------
# INSTALLED APPS — Modular app-per-domain structure
# ---------------------------------------------------------------------------
DJANGO_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
]

THIRD_PARTY_APPS = [
    'rest_framework',
    'rest_framework.authtoken',
    'corsheaders',
    'crispy_forms',
    'crispy_bootstrap5',
]

LOCAL_APPS = [
    'apps.companies',     # Company ownership and access boundaries
    'apps.accounts',      # Authentication, login, user roles
    'apps.core',          # Dashboard, base views, shared utilities
    'apps.admin_panel',   # System administration, user management
    'apps.staff',         # Staff directory, roles, centre allocation
    'apps.centres',       # Centre profiles, KPIs, performance
    'apps.clients',       # Client & stakeholder profiles
    'apps.engagements',   # Engagement lifecycle management
    'apps.finance',       # Revenue, pipeline, financial tracking
    'apps.alerts',        # Risk alerts, notifications
    'apps.analytics',     # Reporting, forecasting, insights
    'apps.communication', # Relationship health, contact tracking
    'apps.ai',            # Phase 3a — Rule-based AI intelligence layer
    'apps.find_smes',     # Database-backed SME map, discovery and navigation
    'apps.documents',     # Secure document libraries and file versioning
    'apps.tasks',         # Persistent lightweight Kanban and task activity
    'apps.billing',       # Invoices, invoice lines, and customer payments
    'apps.expenses',      # Expense capture and management approval workflow
    'apps.accounting',    # Double-entry ledger and accounting periods
    'apps.products',      # Shared product and service catalogue
    'apps.inventory',     # Locations, stock movements, and reorder rules
    'apps.purchasing',    # Suppliers, purchase orders, and goods receipts
    'apps.sales',         # Sales orders, fulfilment, and invoice conversion
    'apps.payroll',       # Restricted employee pay profiles, runs, and payslips
    'apps.academy',       # Admin-managed SME Academy courses and modules
    'apps.marketing',     # Campaign planning and communications providers
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

# ---------------------------------------------------------------------------
# MIDDLEWARE
# ---------------------------------------------------------------------------
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'apps.companies.middleware.CompanyMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'jbs_crm.urls'

# ---------------------------------------------------------------------------
# TEMPLATES — Global templates folder + app dirs
# ---------------------------------------------------------------------------
TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'apps.core.context_processors.suite_navigation',
            ],
        },
    },
]

WSGI_APPLICATION = 'jbs_crm.wsgi.application'

# ---------------------------------------------------------------------------
# DATABASE — SQLite for Phase 1
# ---------------------------------------------------------------------------
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}
if env('DATABASE_URL', default=''):
    DATABASES['default'] = env.db('DATABASE_URL')
    DATABASES['default']['CONN_MAX_AGE'] = 60
    DATABASES['default']['CONN_HEALTH_CHECKS'] = True

# ---------------------------------------------------------------------------
# AUTHENTICATION
# ---------------------------------------------------------------------------
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

AUTH_USER_MODEL = 'accounts.User'
# Usernames are unique within a company; the custom backend always checks company.
SILENCED_SYSTEM_CHECKS = ['auth.W004']

# Optional Marketing credentials; empty values keep planning features available.
TWILIO_EMAIL_API_KEY = env('TWILIO_EMAIL_API_KEY', default='')
TWILIO_EMAIL_API_SECRET = env('TWILIO_EMAIL_API_SECRET', default='')
TWILIO_EMAIL_FROM_ADDRESS = env('TWILIO_EMAIL_FROM_ADDRESS', default='')
TWILIO_EMAIL_FROM_NAME = env('TWILIO_EMAIL_FROM_NAME', default='')
TWILIO_ACCOUNT_SID = env('TWILIO_ACCOUNT_SID', default='')
TWILIO_API_KEY = env('TWILIO_API_KEY', default='')
TWILIO_API_SECRET = env('TWILIO_API_SECRET', default='')
TWILIO_AUTH_TOKEN = env('TWILIO_AUTH_TOKEN', default='')
TWILIO_SMS_FROM_NUMBER = env('TWILIO_SMS_FROM_NUMBER', default='')
TWILIO_MESSAGING_SERVICE_SID = env('TWILIO_MESSAGING_SERVICE_SID', default='')
TWILIO_STATUS_CALLBACK_URL = env('TWILIO_STATUS_CALLBACK_URL', default='')
META_GRAPH_API_VERSION = env('META_GRAPH_API_VERSION', default='v24.0')
META_ACCESS_TOKEN = env('META_ACCESS_TOKEN', default='')
META_APP_SECRET = env('META_APP_SECRET', default='')
META_WEBHOOK_VERIFY_TOKEN = env('META_WEBHOOK_VERIFY_TOKEN', default='')
META_WHATSAPP_PHONE_NUMBER_ID = env('META_WHATSAPP_PHONE_NUMBER_ID', default='')
META_WHATSAPP_BUSINESS_ACCOUNT_ID = env('META_WHATSAPP_BUSINESS_ACCOUNT_ID', default='')
META_FACEBOOK_PAGE_ID = env('META_FACEBOOK_PAGE_ID', default='')
META_FACEBOOK_PAGE_ACCESS_TOKEN = env('META_FACEBOOK_PAGE_ACCESS_TOKEN', default='')
META_INSTAGRAM_USER_ID = env('META_INSTAGRAM_USER_ID', default='')
META_INSTAGRAM_ACCESS_TOKEN = env('META_INSTAGRAM_ACCESS_TOKEN', default='')
MARKETING_PUBLIC_BASE_URL = env('MARKETING_PUBLIC_BASE_URL', default='')

AUTHENTICATION_BACKENDS = [
    'apps.accounts.backends.EmailOrUsernameBackend',
]

LOGIN_URL = '/accounts/login/'
LOGIN_REDIRECT_URL = '/academy/'
LOGOUT_REDIRECT_URL = '/accounts/login/'

# ---------------------------------------------------------------------------
# DJANGO REST FRAMEWORK
# ---------------------------------------------------------------------------
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework.authentication.SessionAuthentication',
        'rest_framework.authentication.TokenAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 20,
    'DEFAULT_RENDERER_CLASSES': [
        'rest_framework.renderers.JSONRenderer',
        'rest_framework.renderers.BrowsableAPIRenderer',  # Enables the browsable API UI
    ],
}

# ---------------------------------------------------------------------------
# CORS — Allow local development
# ---------------------------------------------------------------------------
CORS_ALLOW_ALL_ORIGINS = env('CORS_ALLOW_ALL_ORIGINS')

# FOR DEPLOYMENT: Restrict CORS to trusted origins E.G BELOW: 
# CORS_ALLOWED_ORIGINS = [
#     "https://your-frontend-domain.com",
# ]

# ---------------------------------------------------------------------------
# INTERNATIONALISATION
# ---------------------------------------------------------------------------
LANGUAGE_CODE = 'en-za'
TIME_ZONE = 'Africa/Johannesburg'
USE_I18N = True
USE_TZ = True

# ---------------------------------------------------------------------------
# STATIC & MEDIA FILES
# ---------------------------------------------------------------------------
STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'
STORAGES = {
    'default': {'BACKEND': 'apps.companies.storage.CompanyFileStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}
MEDIA_STORAGE = env('MEDIA_STORAGE', default='filesystem')
if MEDIA_STORAGE == 's3':
    from botocore.config import Config
    s3_options = {
        'access_key': env('S3_ACCESS_KEY_ID'), 'secret_key': env('S3_SECRET_ACCESS_KEY'),
        'bucket_name': env('S3_BUCKET', default='sme-companion'),
        'endpoint_url': env('S3_ENDPOINT_URL', default='http://garage:3900'),
        'region_name': env('S3_REGION', default='garage'), 'addressing_style': 'path',
        'signature_version': 's3v4', 'default_acl': None, 'file_overwrite': False,
        'querystring_auth': True,
        'max_memory_size': 5 * 1024 * 1024,
        'client_config': Config(signature_version='s3v4', s3={'addressing_style': 'path'}, request_checksum_calculation='when_required', response_checksum_validation='when_required'),
    }
    STORAGES['default'] = {'BACKEND': 'apps.companies.s3_storage.CompanyS3Storage', 'OPTIONS': s3_options}
    STORAGES['private_ai'] = {'BACKEND': 'apps.companies.s3_storage.PrivateS3Storage', 'OPTIONS': {**s3_options, 'location': '_private/ai'}}

# ---------------------------------------------------------------------------
# CRISPY FORMS
# ---------------------------------------------------------------------------
CRISPY_ALLOWED_TEMPLATE_PACKS = 'bootstrap5'
CRISPY_TEMPLATE_PACK = 'bootstrap5'

# ---------------------------------------------------------------------------
# DEFAULT PRIMARY KEY
# ---------------------------------------------------------------------------
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ---------------------------------------------------------------------------
# EMAIL — Console backend for dev; swap to SMTP in production via .env
# ---------------------------------------------------------------------------
EMAIL_BACKEND = env('EMAIL_BACKEND', default='django.core.mail.backends.console.EmailBackend')
EMAIL_HOST = env('EMAIL_HOST', default='')
EMAIL_PORT = env.int('EMAIL_PORT', default=587)
EMAIL_HOST_USER = env('EMAIL_HOST_USER', default='')
EMAIL_HOST_PASSWORD = env('EMAIL_HOST_PASSWORD', default='')
EMAIL_USE_TLS = env.bool('EMAIL_USE_TLS', default=True)
EMAIL_USE_SSL = env.bool('EMAIL_USE_SSL', default=False)
EMAIL_TIMEOUT = env.int('EMAIL_TIMEOUT', default=10)
DEFAULT_FROM_EMAIL = env('DEFAULT_FROM_EMAIL', default='SME Ecosystem <noreply@example.com>')
SERVER_EMAIL = DEFAULT_FROM_EMAIL
COMPANY_INTEGRATIONS_UI_ENABLED = env.bool('COMPANY_INTEGRATIONS_UI_ENABLED', default=False)
COMPANY_INTEGRATION_ENCRYPTION_KEY = env('COMPANY_INTEGRATION_ENCRYPTION_KEY', default='')
PUBLIC_APP_URL = env('PUBLIC_APP_URL', default='')
PASSWORD_RESET_TIMEOUT = 86400


# ---------------------------------------------------------------------------
# MESSAGE TAGS — Maps Django messages to Bootstrap alert classes
# ---------------------------------------------------------------------------
from django.contrib.messages import constants as messages
MESSAGE_TAGS = {
    messages.DEBUG:   'secondary',
    messages.INFO:    'info',
    messages.SUCCESS: 'success',
    messages.WARNING: 'warning',
    messages.ERROR:   'danger',
}

# Account and academy messages are queued transactionally and sent after commit.
TRANSACTIONAL_EMAILS_ENABLED = env.bool('TRANSACTIONAL_EMAILS_ENABLED', default=True)
EMAIL_DELIVERY_ASYNC = env.bool('EMAIL_DELIVERY_ASYNC', default=False)
EMAIL_WORKER_POLL_SECONDS = max(1, env.int('EMAIL_WORKER_POLL_SECONDS', default=5))

EMAIL_VERIFICATION_TTL_SECONDS = 86400
EMAIL_VERIFICATION_RESEND_SECONDS = 60

# Stream large textbook file parts to temporary disk rather than application RAM.
FILE_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024
AI_MAX_UPLOAD_BYTES = 300 * 1024 * 1024
