"""Run funding regression tests with Python socket connections disabled.

Public feed responses are mocked by the tests. No SMTP, publisher or telemetry
connection is needed or permitted during this validation.
"""
import os
from pathlib import Path
import socket
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'jbs_crm.settings.development')
os.environ['OTEL_SDK_DISABLED'] = 'true'
os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
os.environ['DO_NOT_TRACK'] = '1'


def deny_connection(*args, **kwargs):
    raise RuntimeError('Outbound connections are disabled for offline funding tests.')


if __name__ == '__main__':
    with patch.object(socket.socket, 'connect', deny_connection), patch.object(socket.socket, 'connect_ex', deny_connection):
        import django
        django.setup()
        from django.core.management import call_command
        call_command('test', 'apps.academy.tests.test_funding_sources',
            'apps.academy.tests.test_management_funding', 'apps.academy.tests.test_api',
            interactive=False, verbosity=1)
