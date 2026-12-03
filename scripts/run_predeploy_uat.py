"""Isolated local workflow server. Never uses the application's real database/mail.

Run with .demo-venv/Scripts/python.exe scripts/run_predeploy_uat.py
"""
import json
import os
from pathlib import Path
import secrets
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ['DJANGO_SETTINGS_MODULE'] = 'jbs_crm.settings.development'
from django.conf import settings
area = ROOT / '.company-backups' / 'predeploy-uat'
area.mkdir(parents=True, exist_ok=True)
settings.DATABASES['default']['NAME'] = area / 'uat.sqlite3'
settings.MEDIA_ROOT = area / 'media'
settings.EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
settings.EMAIL_DELIVERY_ASYNC = True
settings.PUBLIC_APP_URL = 'http://127.0.0.1:5067'
settings.ALLOWED_HOSTS = ['127.0.0.1','localhost','testserver']
settings.PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
settings.TEMPLATES[0]['APP_DIRS'] = False
settings.TEMPLATES[0]['OPTIONS']['loaders'] = ['django.template.loaders.filesystem.Loader', 'django.template.loaders.app_directories.Loader']
import django
django.setup()
from django.core.management import call_command
from django.test import Client
from apps.companies.models import Company
from apps.accounts.models import User
from django.utils import timezone
from apps.academy.business_diagnostic import questionnaire

call_command('migrate', interactive=False, verbosity=0)
platform = Company.objects.get(pk=1)
company, _ = Company.objects.get_or_create(slug='predeploy-uat', defaults={'name':'Companion Workflow Demo'})
fixtures = {}
for role, workspace in [('platform',platform),('owner',company),('staff',company)]:
    user, created = User.all_companies.get_or_create(company=workspace, username='predeploy-'+role,
        defaults={'role':'staff' if role == 'staff' else 'admin','first_name':role.title(), 'email':role+'@predeploy.example.test'})
    if created:
        user.set_password(secrets.token_urlsafe(32))
    user.verified_email = user.email
    user.email_verified_at = timezone.now()
    user.save()
    client = Client()
    client.force_login(user)
    fixtures[role] = {'id':user.pk,'company_id':workspace.pk,'session':client.cookies['sessionid'].value}
fixtures['questionnaire'] = questionnaire()
(area/'fixtures.json').write_text(json.dumps(fixtures),encoding='utf-8')
print('Isolated UAT ready on http://127.0.0.1:5067. SMTP is captured locally.', flush=True)
call_command('runserver','127.0.0.1:5067',use_reloader=False,verbosity=0)
