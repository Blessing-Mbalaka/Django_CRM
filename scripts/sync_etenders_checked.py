"""Verify the importer with anonymous Treasury-only network access.

No other funding sources, SMTP or telemetry destinations are permitted by this
validation runner. The regular application importer remains independently usable.
"""
import os
from pathlib import Path
import socket
import sys
from unittest.mock import patch
from urllib.parse import urlsplit, parse_qs

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'jbs_crm.settings.development')
os.environ['OTEL_SDK_DISABLED'] = 'true'
os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
os.environ['DO_NOT_TRACK'] = '1'

HOST = 'ocds-api.etenders.gov.za'
ALLOWED_ADDRESSES = {item[4][0] for item in socket.getaddrinfo(HOST, 443, type=socket.SOCK_STREAM)}
ALLOWED_CONNECTIONS = {(address, 443) for address in ALLOWED_ADDRESSES}
# Respect the environment's managed HTTPS proxy. The prepared HTTP request is
# still restricted to Treasury below, before requests can use that proxy.
import requests
for proxy in requests.utils.get_environ_proxies('https://'+HOST).values():
    parsed_proxy = urlsplit(proxy)
    if parsed_proxy.hostname:
        port = parsed_proxy.port or (443 if parsed_proxy.scheme == 'https' else 80)
        ALLOWED_CONNECTIONS.update((item[4][0], port) for item in socket.getaddrinfo(parsed_proxy.hostname, port, type=socket.SOCK_STREAM))
original_connect = socket.socket.connect
original_connect_ex = socket.socket.connect_ex


def checked_connect(self, address):
    if not isinstance(address, tuple) or (address[0], address[1]) not in ALLOWED_CONNECTIONS:
        raise RuntimeError('Blocked a connection outside the Treasury HTTPS allowlist.')
    return original_connect(self, address)


def checked_connect_ex(self, address):
    if not isinstance(address, tuple) or (address[0], address[1]) not in ALLOWED_CONNECTIONS:
        raise RuntimeError('Blocked a connection outside the Treasury HTTPS allowlist.')
    return original_connect_ex(self, address)


if __name__ == '__main__':
    import requests
    original_send = requests.Session.send

    def checked_send(self, request, **kwargs):
        target = urlsplit(request.url)
        if (target.scheme != 'https' or target.hostname != HOST or request.method != 'GET' or request.body
                or not target.path.startswith('/api/OCDSReleases')
                or set(parse_qs(target.query)) - {'PageNumber', 'PageSize', 'dateFrom', 'dateTo'}):
            raise RuntimeError('Only anonymous Treasury API GET requests are permitted.')
        for header in ('Authorization', 'Cookie', 'Proxy-Authorization'):
            request.headers.pop(header, None)
        return original_send(self, request, **kwargs)

    with patch.object(socket.socket, 'connect', checked_connect), patch.object(socket.socket, 'connect_ex', checked_connect_ex), patch.object(requests.Session, 'send', checked_send):
        import django
        django.setup()
        from django.core.management import call_command
        call_command('sync_funding', source='etenders', pages=1, page_size=25, days=7)
