"""Add steamapp.co.za's HTTP route to the existing shared VPS proxy.

Run with python3 as root on the VPS after the port-8000 Host check succeeds.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

PROXY = 'coffee-n-chill-production-proxy-1'
NETWORK = 'coffee-n-chill-production_default'
PROJECT = Path('/root/applications/CoffeeNChill')
INGRESS = Path('/root/applications/shared-ingress')
SITE = INGRESS / 'steamapp.conf'
OVERRIDE = PROJECT / 'compose.vashandi.yaml'
DESTINATION = '/etc/nginx/conf.d/steamapp.conf'

CONFIG = '''server {
    listen 80;
    server_name steamapp.co.za www.steamapp.co.za;
    location ^~ /.well-known/acme-challenge/ {
        root /var/www/certbot;
        default_type text/plain;
        try_files $uri =404;
    }
    location / {
        proxy_pass http://172.18.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_read_timeout 180s;
    }
}
'''


def run(args, **kwargs):
    return subprocess.run([str(a) for a in args], check=True, **kwargs)


def compose(*args):
    return ['docker', 'compose', '-p', 'coffee-n-chill-production',
            '-f', 'compose.production.yaml', '-f', 'compose.vashandi.yaml', *args]


def request(url, host):
    req = urllib.request.Request(url, headers={'Host': host}, method='HEAD')
    # Test the first response; app-generated redirects are valid too.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    try:
        with opener.open(req, timeout=15) as response:
            code = response.status
    except urllib.error.HTTPError as exc:
        code = exc.code
    if code < 200 or code >= 400:
        raise RuntimeError(f'{host} returned HTTP {code} from {url}')
    return code


def request_ready(url, host, attempts=15):
    for attempt in range(attempts):
        try:
            return request(url, host)
        except (OSError, RuntimeError):
            # A starting proxy can reset TCP before sending an HTTP response.
            if attempt == attempts - 1:
                raise
            time.sleep(1)


def main():
    if os.geteuid() != 0:
        raise RuntimeError('Run as root on the VPS.')
    info = json.loads(run(['docker', 'inspect', PROXY], capture_output=True,
                          text=True).stdout)[0]
    network = info['NetworkSettings']['Networks'].get(NETWORK)
    if not network or network['Gateway'] != '172.18.0.1':
        raise RuntimeError('Proxy gateway has changed; inspect before configuring the route.')
    for host in ['steamapp.co.za', 'www.steamapp.co.za']:
        print('PASS app Host check:', host, request('http://127.0.0.1:8000/', host), flush=True)
    original = OVERRIDE.read_text()
    line = f'      - {SITE}:{DESTINATION}:ro\n'
    modified = original
    if line not in original:
        if DESTINATION in original or original.count('    volumes:\n') != 1:
            raise RuntimeError('Unexpected proxy Compose structure; no files changed.')
        modified = original.replace('    volumes:\n', '    volumes:\n' + line)
    if SITE.exists() and SITE.read_text() != CONFIG:
        raise RuntimeError('A different Steam route already exists; inspect it before replacing it.')
    backup = INGRESS / ('steam-backups-' + str(time.time_ns()))
    backup.mkdir(mode=0o700)
    shutil.copy2(OVERRIDE, backup / OVERRIDE.name)
    (backup / OVERRIDE.name).chmod(0o600)
    if SITE.exists():
        shutil.copy2(SITE, backup / SITE.name)
    print('Configuration backup:', backup, flush=True)
    SITE.write_text(CONFIG)
    SITE.chmod(0o644)
    # Validate all active proxy routes plus Steam using a temporary container.
    # It shares the proxy network but binds no host ports.
    args = ['docker', 'run', '--rm', '--network', NETWORK]
    mounted = False
    for mount in info['Mounts']:
        if mount['Type'] != 'bind':
            raise RuntimeError('Unexpected proxy mount type; inspect before proceeding.')
        if mount['Destination'] == DESTINATION:
            if mount['Source'] != str(SITE):
                raise RuntimeError('An existing Steam mount uses a different source.')
            mounted = True
        args += ['--mount', f"type=bind,src={mount['Source']},dst={mount['Destination']},readonly"]
    if not mounted:
        args += ['--mount', f'type=bind,src={SITE},dst={DESTINATION},readonly']
    run([*args, info['Image'], 'nginx', '-t'])
    OVERRIDE.write_text(modified)
    try:
        run(compose('config', '--quiet'), cwd=PROJECT)
        if mounted:
            run(['docker', 'exec', PROXY, 'nginx', '-t'])
            run(['docker', 'exec', PROXY, 'nginx', '-s', 'reload'])
        else:
            run(compose('up', '-d', '--no-deps', 'proxy'), cwd=PROJECT)
    except Exception:
        OVERRIDE.write_text(original)
        if not mounted:
            run(compose('up', '-d', '--no-deps', 'proxy'), cwd=PROJECT)
        raise
    for host in ['steamapp.co.za', 'www.steamapp.co.za']:
        code = request_ready('http://127.0.0.1/', host)
        print('PASS Nginx route:', host, 'HTTP', code, flush=True)
    run(['docker', 'exec', PROXY, 'nginx', '-t'])
    print('Steam HTTP route installed. Public DNS must point to 162.35.180.105.', flush=True)
    print('HTTPS for Steam has not been configured by this script.', flush=True)


def ready_domains():
    ready = []
    for host in ['www.steamapp.co.za', 'steamapp.co.za']:
        answer = run(['dig', '-4', '@1.1.1.1', host, 'A', '+time=3', '+tries=1',
                      '+noall', '+comments', '+answer'], capture_output=True, text=True).stdout
        addresses = [line.split()[4] for line in answer.splitlines()
                     if len(line.split()) >= 5 and line.split()[3] == 'A']
        if 'status: NOERROR' in answer and addresses and set(addresses) == {'162.35.180.105'}:
            ready.append(host)
            print('PASS public DNS:', host, flush=True)
        else:
            print('DNS not ready for this VPS:', host, flush=True)
    if 'www.steamapp.co.za' not in ready:
        raise RuntimeError('www.steamapp.co.za must resolve publicly to 162.35.180.105 first.')
    return ready


def tls_config(domains):
    names = ' '.join(domains)
    text = '''server {
    listen 80;
    server_name NAMES;
    location ^~ /.well-known/acme-challenge/ {
        root /var/www/certbot;
        default_type text/plain;
        try_files $uri =404;
    }
    location / { return 301 https://$host$request_uri; }
}
server {
    listen 443 ssl;
    server_name NAMES;
    ssl_certificate /etc/letsencrypt/live/steamapp.co.za/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/steamapp.co.za/privkey.pem;
    location / {
        proxy_pass http://172.18.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_read_timeout 180s;
    }
}
'''.replace('NAMES', names)
    pending = [h for h in ['steamapp.co.za', 'www.steamapp.co.za'] if h not in domains]
    if pending:
        text += CONFIG.replace('steamapp.co.za www.steamapp.co.za', ' '.join(pending))
    return text


def certbot(*args):
    return ['docker', 'run', '--rm',
            '-v', str(INGRESS / 'letsencrypt') + ':/etc/letsencrypt',
            '-v', str(INGRESS / 'acme') + ':/var/www/certbot',
            'certbot/certbot', *args]


def secure(email):
    if not email or '@' not in email:
        raise RuntimeError('Provide --email with your certificate contact address.')
    info = json.loads(run(['docker', 'inspect', PROXY], capture_output=True, text=True).stdout)[0]
    if not any(m['Destination'] == DESTINATION and m['Source'] == str(SITE) for m in info['Mounts']):
        raise RuntimeError('Install the Steam HTTP route first.')
    network = info['NetworkSettings']['Networks'].get(NETWORK)
    if not network or network['Gateway'] != '172.18.0.1':
        raise RuntimeError('The proxy gateway changed; inspect before updating HTTPS.')
    domains = ready_domains()
    app_root = Path('/root/applications/STEM_APP')
    settings_file = app_root / 'stem_app/settings.py'
    previous_settings = settings_file.read_text()
    marker_start = '# BEGIN STEAM SHARED PROXY HTTPS\n'
    marker_end = '# END STEAM SHARED PROXY HTTPS\n'
    updated = previous_settings
    if marker_start in updated:
        if updated.count(marker_start) != 1 or updated.count(marker_end) != 1:
            raise RuntimeError('Unexpected existing HTTPS settings block.')
        start = updated.index(marker_start)
        end = updated.index(marker_end) + len(marker_end)
        updated = updated[:start] + updated[end:]
    updated = updated.rstrip() + '\n\n' + marker_start + '''SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
CSRF_TRUSTED_ORIGINS = list(dict.fromkeys([
    *globals().get("CSRF_TRUSTED_ORIGINS", []),
    "https://steamapp.co.za", "https://www.steamapp.co.za",
]))
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
''' + marker_end
    compile(updated, str(settings_file), 'exec')
    pid = run(['systemctl', 'show', 'stem-app.service', '-p', 'MainPID', '--value'],
              capture_output=True, text=True).stdout.strip()
    if not pid.isdigit() or pid == '0':
        raise RuntimeError('Steam service is not running.')
    if Path('/proc', pid, 'cwd').resolve() != app_root:
        raise RuntimeError('Steam service uses an unexpected working directory.')
    # Reuse the running service environment for Django checks without printing it.
    service_env = {}
    for entry in Path('/proc', pid, 'environ').read_bytes().split(b'\0'):
        if b'=' in entry:
            key, value = entry.split(b'=', 1)
            service_env[os.fsdecode(key)] = os.fsdecode(value)
    certificate = INGRESS / 'letsencrypt/live/steamapp.co.za/fullchain.pem'
    if certificate.exists():
        sans = run(['openssl', 'x509', '-in', certificate, '-noout', '-ext', 'subjectAltName'],
                   capture_output=True, text=True).stdout
        for host in ['steamapp.co.za', 'www.steamapp.co.za']:
            if 'DNS:' + host in sans and host not in domains:
                raise RuntimeError('An existing certificate covers ' + host + '; restore its DNS before updating.')
    token = 'steam-check-' + str(time.time_ns())
    challenge = INGRESS / 'acme/.well-known/acme-challenge' / token
    challenge.parent.mkdir(parents=True, exist_ok=True)
    challenge.parent.chmod(0o755)
    challenge.write_text(token)
    challenge.chmod(0o644)
    try:
        for host in domains:
            body = run(['curl', '--fail', '--silent', '--show-error', '--noproxy', '*',
                        '--resolve', host + ':80:127.0.0.1',
                        'http://' + host + '/.well-known/acme-challenge/' + token],
                       capture_output=True, text=True).stdout
            if body != token:
                raise RuntimeError('Certificate challenge route failed for ' + host)
            print('PASS certificate challenge route:', host, flush=True)
    finally:
        challenge.unlink(missing_ok=True)
    args = ['certonly', '--webroot', '-w', '/var/www/certbot', '--non-interactive',
            '--agree-tos', '--email', email, '--cert-name', 'steamapp.co.za', '--expand']
    for host in domains:
        args += ['-d', host]
    run(certbot(*args))
    previous_site = SITE.read_text()
    backup = INGRESS / ('steam-https-backups-' + str(time.time_ns()))
    backup.mkdir(mode=0o700)
    for path in [settings_file, SITE]:
        saved = backup / path.name
        shutil.copy2(path, saved)
        saved.chmod(0o600)
    print('Configuration backup:', backup, flush=True)
    django_restarted = False
    try:
        settings_file.write_text(updated)
        run([app_root / '.venv/bin/python', 'manage.py', 'check'], cwd=app_root, env=service_env)
        django_restarted = True
        run(['systemctl', 'restart', 'stem-app.service'])
        for host in domains:
            request_ready('http://127.0.0.1:8000/', host)
        SITE.write_text(tls_config(domains))
        run(['docker', 'exec', PROXY, 'nginx', '-t'])
    except Exception:
        settings_file.write_text(previous_settings)
        SITE.write_text(previous_site)
        if django_restarted:
            run(['systemctl', 'restart', 'stem-app.service'])
        raise
    run(['docker', 'exec', PROXY, 'nginx', '-s', 'reload'])
    for host in domains:
        status = run(['curl', '--fail', '--silent', '--show-error', '--retry', '8',
                      '--retry-all-errors', '--retry-delay', '1', '--max-time', '15',
                      '--noproxy', '*', '--resolve', host + ':443:127.0.0.1',
                      '--output', '/dev/null', '--write-out', '%{http_code}',
                      'https://' + host + '/'], capture_output=True, text=True).stdout.strip()
        if not status.startswith(('2', '3')):
            raise RuntimeError('Unexpected HTTPS status: ' + status)
        print('PASS HTTPS, certificate validated:', host, status, flush=True)
    cron = Path('/etc/cron.d/steamapp-certificate')
    cron.write_text('SHELL=/bin/sh\nPATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin\n'
                    '41 2,14 * * * root /usr/bin/python3 /opt/sme-companion/deploy/configure_steam.py --renew '
                    '>> /var/log/steamapp-certificate.log 2>&1\n')
    cron.chmod(0o644)
    run(['systemctl', 'enable', '--now', 'cron'])
    print('Steam HTTPS enabled: https://www.steamapp.co.za', flush=True)
    if 'steamapp.co.za' not in domains:
        print('The root domain still needs its A record. Rerun --https after it resolves to include it.', flush=True)


def renew():
    run(certbot('renew', '--cert-name', 'steamapp.co.za', '--quiet', '--non-interactive'))
    run(['docker', 'exec', PROXY, 'nginx', '-t'])
    run(['docker', 'exec', PROXY, 'nginx', '-s', 'reload'])


if __name__ == '__main__':
    try:
        parser = argparse.ArgumentParser(description=__doc__)
        modes = parser.add_mutually_exclusive_group()
        modes.add_argument('--https', action='store_true')
        modes.add_argument('--renew', action='store_true')
        parser.add_argument('--email')
        args = parser.parse_args()
        if os.geteuid() != 0:
            raise RuntimeError('Run as root on the VPS.')
        import fcntl
        with Path('/opt/sme-companion/.deploy.lock').open('w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if args.https:
                secure(args.email)
            elif args.renew:
                renew()
            else:
                main()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print('Steam setup stopped:', exc, file=sys.stderr)
        sys.exit(1)
