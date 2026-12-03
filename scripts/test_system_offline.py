"""Run system regressions with all outbound sockets disabled and synthetic mail.

Uses fast Django test hashing; production hashing is unchanged. Optional command
line arguments select test labels. No requests to SMTP or live API providers.
"""
import os
from pathlib import Path
import socket
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'jbs_crm.settings.development')
os.environ['OTEL_SDK_DISABLED'] = 'true'
os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
os.environ['DO_NOT_TRACK'] = '1'


def deny_connection(*args, **kwargs):
    raise RuntimeError('Outbound connections are disabled during system tests.')


if __name__ == '__main__':
    with patch.object(socket.socket, 'connect', deny_connection), patch.object(socket.socket, 'connect_ex', deny_connection):
        import django
        django.setup()
        from django.conf import settings
        from django.core.management import call_command
        settings.EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
        settings.PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
        call_command('test', *(sys.argv[1:] or ['apps', 'functionalities']), interactive=False, verbosity=1)
