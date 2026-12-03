"""Read-only HTTPS source browser with exact host allowlists and DNS pinning."""
import http.client
import ipaddress
import re
import socket
import ssl
import time
from html.parser import HTMLParser
from urllib.parse import urlsplit, urljoin, urlunsplit

from apps.ai.models import AllowedWebsite, AIConfiguration

MAX_WEB_BYTES = 2 * 1024 * 1024


def normalize_hostname(value):
    value = value.strip().lower()
    if value.endswith('.'):
        value = value[:-1]
    if any(char in value for char in '/:@?#\\%') or not value or '*' in value:
        raise ValueError('Enter an exact hostname, for example openstax.org, without scheme, path or wildcard.')
    try:
        value = value.encode('idna').decode('ascii')
        ipaddress.ip_address(value)
    except ValueError:
        pass
    else:
        raise ValueError('IP address sources are not allowed.')
    if len(value) > 253 or '.' not in value or any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label) for label in value.split('.')):
        raise ValueError('A valid public hostname is required.')
    return value


def validate_url(url, company_id):
    if len(url) > 1000 or any(ord(char) < 33 for char in url) or '\\' in url:
        raise ValueError('Invalid source URL.')
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or parsed.username or parsed.password or parsed.port not in (None, 443) or parsed.fragment:
        raise ValueError('Use a public HTTPS page without credentials, a custom port or fragment.')
    host = normalize_hostname(parsed.hostname or '')
    if not AllowedWebsite.objects.filter(company_id=company_id, hostname=host, enabled=True).exists():
        raise ValueError('The exact website hostname is not on this company\'s allowlist.')
    return parsed, host


def public_address(host):
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    if not addresses:
        raise ValueError('Website DNS did not return an address.')
    for item in addresses:
        address = ipaddress.ip_address(item[4][0])
        if not address.is_global or address.is_multicast or getattr(address, 'ipv4_mapped', None):
            raise ValueError('Website resolves to a restricted network address.')
    return addresses[0][4][0]


class PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host, address, timeout=10):
        super().__init__(host, timeout=timeout, context=ssl.create_default_context())
        self.pinned_address = address

    def connect(self):
        connection = socket.create_connection((self.pinned_address, 443), timeout=self.timeout)
        try:
            self.sock = self._context.wrap_socket(connection, server_hostname=self.host)
        except Exception:
            connection.close()
            raise


class PageText(HTMLParser):
    SKIP = {'script', 'style', 'nav', 'footer', 'header', 'noscript', 'svg', 'form', 'template'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ignored = []
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.ignored.append(tag)
        if tag in ('p', 'br', 'div', 'li', 'h1', 'h2', 'h3', 'tr') and not self.ignored:
            self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag in self.ignored:
            self.ignored = self.ignored[:self.ignored.index(tag)]

    def handle_data(self, data):
        if not self.ignored:
            self.parts.append(data)


def fetch_page(url, company_id):
    if not AIConfiguration.objects.filter(company_id=company_id, web_enabled=True).exists():
        raise ValueError('Enable website sources in AI Configuration first.')
    deadline = time.monotonic() + 25
    for redirect in range(4):
        parsed, host = validate_url(url, company_id)
        address = public_address(host)
        connection = PinnedHTTPSConnection(host, address, timeout=8)
        try:
            path = urlunsplit(('', '', parsed.path or '/', parsed.query, ''))
            connection.request('GET', path, headers={'User-Agent': 'SME-Source-Reader/1.0', 'Accept': 'text/html,text/plain', 'Accept-Encoding': 'identity'})
            response = connection.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                target = response.getheader('Location')
                if not target or redirect == 3:
                    raise ValueError('Website redirected too many times or returned an invalid redirect.')
                url = urljoin(url, target)
                continue  # Revalidate host, scheme and DNS at every hop.
            if response.status != 200:
                raise ValueError(f'Website returned HTTP {response.status}.')
            content_type = (response.getheader('Content-Type') or '').split(';')[0].lower()
            if content_type not in ('text/html', 'text/plain') or response.getheader('Content-Encoding', 'identity') != 'identity':
                raise ValueError('Only uncompressed HTML and plain text pages are supported.')
            data = bytearray()
            while True:
                if time.monotonic() > deadline:
                    raise ValueError('Website read exceeded the time limit.')
                block = response.read1(16384)
                if not block:
                    break
                data.extend(block)
                if len(data) > MAX_WEB_BYTES:
                    raise ValueError('Website exceeds the 2 MB limit.')
            text = bytes(data).decode('utf-8', errors='replace')
            if content_type == 'text/html':
                parser = PageText()
                parser.feed(text)
                text = ''.join(parser.parts)
            return url, text
        finally:
            connection.close()
    raise ValueError('Website redirect limit exceeded.')
