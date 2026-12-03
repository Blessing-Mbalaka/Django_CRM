"""Strict offline inventory tests; run with python -I -S.

No site startup hooks, DNS, socket egress or child processes are permitted.
Synthetic Django test mail is captured in memory.
"""
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '.demo-venv' / 'Lib' / 'site-packages'))
sys.path.insert(0, str(ROOT))
os.environ['DJANGO_SETTINGS_MODULE'] = 'jbs_crm.settings.development'
os.environ['OTEL_SDK_DISABLED'] = 'true'
os.environ['DO_NOT_TRACK'] = '1'
os.environ['POWERSHELL_TELEMETRY_OPTOUT'] = '1'


def offline_audit(event, args):
    if event in {'socket.connect', 'socket.getaddrinfo', 'socket.gethostbyname', 'socket.sendto', 'subprocess.Popen', 'os.system', 'os.posix_spawn'}:
        raise RuntimeError('Network and subprocess activity are disabled during isolated inventory tests.')


sys.addaudithook(offline_audit)
import django
django.setup()
from django.conf import settings
from django.core.management import call_command
settings.EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
settings.PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
call_command('test', *(sys.argv[1:] or ['apps.inventory.test_scanning', 'apps.inventory.tests', 'apps.sales.tests', 'apps.products.tests']), interactive=False, verbosity=1)
