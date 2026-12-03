"""Serve the development app on a private Wi-Fi address with matching QR links.

Example: .demo-venv/Scripts/python.exe scripts/run_lan_demo.py --address 192.168.7.108
Uses the existing development database and accounts; does not seed or send mail.
"""
import argparse
import ipaddress
import os
from pathlib import Path
import sys

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--address', required=True)
parser.add_argument('--port', type=int, default=8000)
args = parser.parse_args()
address = ipaddress.ip_address(args.address)
if address.version != 4 or not address.is_private or address.is_loopback or address.is_unspecified:
    parser.error('Use the private IPv4 address of your Wi-Fi adapter.')
if not 1024 <= args.port <= 65535:
    parser.error('Use a port between 1024 and 65535.')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ['DJANGO_SETTINGS_MODULE'] = 'jbs_crm.settings.development'
from django.conf import settings
origin = f'http://{address}:{args.port}'
settings.PUBLIC_APP_URL = origin
settings.ALLOWED_HOSTS = ['localhost', '127.0.0.1', str(address)]
settings.CSRF_TRUSTED_ORIGINS = [origin]
settings.SECURE_SSL_REDIRECT = False
settings.SESSION_COOKIE_SECURE = False
settings.CSRF_COOKIE_SECURE = False
import django
django.setup()
from django.core.management import call_command
print(f'Wi-Fi demo: {origin}/inventory/scan/ — sign in with your existing account.', flush=True)
call_command('runserver', f'{address}:{args.port}', use_reloader=False)
