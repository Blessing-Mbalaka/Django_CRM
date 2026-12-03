"""Connect this deployment to the inspected shared VPS proxy; run as root on VPS.

python3 deploy/configure_domain.py prepare
python3 deploy/configure_domain.py certificate --email YOUR_EMAIL
python3 deploy/configure_domain.py https
"""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = Path('/opt/sme-companion')
PROXY_ROOT = Path('/root/applications/CoffeeNChill')
INGRESS = Path('/root/applications/shared-ingress')
PROXY = 'coffee-n-chill-production-proxy-1'
NETWORK = 'coffee-n-chill-production_default'
DOMAIN = 'tdfsd.co.za'
SITE = INGRESS / 'sme-companion.conf'


def run(args, **kwargs):
    return subprocess.run([str(a) for a in args], check=True, **kwargs)


def output(args, **kwargs):
    try:
        return run(args, capture_output=True, text=True, **kwargs).stdout.strip()
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or '').strip() or 'No diagnostic output returned.'
        raise RuntimeError(f'Command failed with exit status {exc.returncode}: {detail}') from None


def app(*args):
    return ['docker', 'compose', '--env-file', '.env.production',
            '-f', 'compose.production.yaml', *args]


def proxy(*args):
    return ['docker', 'compose', '-p', 'coffee-n-chill-production',
            '-f', 'compose.production.yaml', '-f', 'compose.vashandi.yaml', *args]


def config(https=False):
    text = '''server {
    listen 80;
    server_name tdfsd.co.za www.tdfsd.co.za;
    location ^~ /.well-known/acme-challenge/ {
        root /var/www/certbot;
        default_type text/plain;
        try_files $uri =404;
    }
    location / { RETURN }
}
'''
    text = text.replace('RETURN', 'return 301 https://$host$request_uri;' if https
                        else 'return 503;')
    if https:
        text += '''server {
    listen 443 ssl;
    server_name tdfsd.co.za www.tdfsd.co.za;
    ssl_certificate /etc/letsencrypt/live/tdfsd.co.za/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/tdfsd.co.za/privkey.pem;
    resolver 127.0.0.11 valid=30s ipv6=off;
    set $sme_app http://sme-companion-web-1:80;
    client_max_body_size 310m;
    location / {
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_read_timeout 130s;
        proxy_pass $sme_app$request_uri;
    }
}
'''
    return text


def candidate_check(info):
    # Check the complete proxy configuration before recreating its container.
    args = ['docker', 'run', '--rm', '--network', NETWORK]
    mounted = set()
    for mount in info['Mounts']:
        if mount['Type'] != 'bind':
            raise RuntimeError('Unexpected proxy volume type; inspect before proceeding.')
        mounted.add(mount['Destination'])
        args += ['--mount', f"type=bind,src={mount['Source']},dst={mount['Destination']},readonly"]
    destination = '/etc/nginx/conf.d/sme-companion.conf'
    if destination not in mounted:
        args += ['--mount', f'type=bind,src={SITE},dst={destination},readonly']
    run([*args, info['Image'], 'nginx', '-t'])


def prepare():
    compose = ROOT / 'compose.production.yaml'
    override = PROXY_ROOT / 'compose.vashandi.yaml'
    env = ROOT / '.env.production'
    info = json.loads(output(['docker', 'inspect', PROXY]))[0]
    if NETWORK not in info['NetworkSettings']['Networks']:
        raise RuntimeError('The expected shared proxy network is missing.')
    source = compose.read_text()
    shared = '  ingress:\n    external: true\n    name: ' + NETWORK + '\n'
    old_web = '    volumes: [./deploy/nginx.conf:/etc/nginx/conf.d/default.conf:ro]\n    networks: [app]'
    new_web = old_web.replace('[app]', '[app, ingress]')
    if shared not in source:
        if source.count(old_web) != 1 or source.count('networks:\n  app:\nvolumes:') != 1:
            raise RuntimeError('Unexpected application Compose structure; no files changed.')
        source = source.replace(old_web, new_web).replace(
            'networks:\n  app:\nvolumes:', 'networks:\n  app:\n' + shared + 'volumes:')
    elif new_web not in source:
        raise RuntimeError('Ingress exists but web is not connected; inspect Compose.')
    mounted_site = f'      - {SITE}:/etc/nginx/conf.d/sme-companion.conf:ro\n'
    proxy_source = override.read_text()
    if mounted_site not in proxy_source:
        if proxy_source.count('    volumes:\n') != 1:
            raise RuntimeError('Unexpected proxy Compose structure; no files changed.')
        proxy_source = proxy_source.replace('    volumes:\n', '    volumes:\n' + mounted_site)
    env_source = env.read_text()
    host_match = re.search(r'^ALLOWED_HOSTS=(.*)$', env_source, flags=re.M)
    hosts = host_match.group(1).strip().strip("'\"").split(',') if host_match else []
    hosts = list(dict.fromkeys([h.strip() for h in hosts if h.strip()] +
                              [DOMAIN, 'www.' + DOMAIN, 'sme-companion.co.za', 'localhost', '127.0.0.1']))
    for key, value in {
        'ALLOWED_HOSTS': ','.join(hosts),
        'PUBLIC_APP_URL': 'https://' + DOMAIN,
        'CSRF_TRUSTED_ORIGINS': f'https://{DOMAIN},https://www.{DOMAIN}',
    }.items():
        line = f"{key}='{value}'"
        if re.search(r'^' + key + r'=.*$', env_source, flags=re.M):
            env_source = re.sub(r'^' + key + r'=.*$', lambda _: line, env_source, flags=re.M)
        else:
            env_source = env_source.rstrip() + '\n' + line + '\n'
    backup = INGRESS / ('sme-backups-' + str(time.time_ns()))
    backup.mkdir(mode=0o700)
    for path in [compose, override, env, SITE]:
        if path.exists():
            saved = backup / path.name
            shutil.copy2(path, saved)
            saved.chmod(0o600)
    print('Private configuration backup:', backup, flush=True)
    compose.write_text(source)
    env.write_text(env_source)
    env.chmod(0o600)
    # Preserve a working HTTPS site when this preparation is rerun.
    ready = all((INGRESS / 'letsencrypt/live' / DOMAIN / n).exists()
                for n in ['fullchain.pem', 'privkey.pem'])
    SITE.write_text(config(ready))
    SITE.chmod(0o644)
    try:
        candidate_check(info)
        override.write_text(proxy_source)
        run(app('config', '--quiet'), cwd=ROOT)
        run(proxy('config', '--quiet'), cwd=PROXY_ROOT)
    except Exception:
        for path in [compose, override, env, SITE]:
            saved = backup / path.name
            if saved.exists():
                path.write_bytes(saved.read_bytes())
        raise
    # Keep the currently published loopback port when the app is recreated.
    current_port = output(app('port', 'web', '80'), cwd=ROOT)
    if not re.fullmatch(r'127\.0\.0\.1:\d+', current_port):
        raise RuntimeError('Unexpected current app port; inspect before recreating services.')
    os.environ['APP_BIND_PORT'] = current_port.rsplit(':', 1)[1]
    run(app('up', '-d', '--no-deps', 'backend', 'ai-worker', 'email-worker'), cwd=ROOT)
    for _ in range(90):
        state = output(['docker', 'inspect', '--format', '{{.State.Health.Status}}',
                        'sme-companion-backend-1'])
        if state == 'healthy':
            break
        time.sleep(2)
    else:
        raise RuntimeError('Backend did not become healthy; inspect backend logs.')
    run(app('up', '-d', '--no-deps', 'web'), cwd=ROOT)
    existing_mounts = [m['Destination'] for m in info['Mounts']]
    if '/etc/nginx/conf.d/sme-companion.conf' not in existing_mounts:
        try:
            run(proxy('up', '-d', '--no-deps', 'proxy'), cwd=PROXY_ROOT)
        except Exception:
            override.write_bytes((backup / override.name).read_bytes())
            run(proxy('up', '-d', '--no-deps', 'proxy'), cwd=PROXY_ROOT)
            raise
    else:
        run(['docker', 'exec', PROXY, 'nginx', '-t'])
        run(['docker', 'exec', PROXY, 'nginx', '-s', 'reload'])
    token = 'sme-check-' + str(time.time_ns())
    challenge = INGRESS / 'acme/.well-known/acme-challenge' / token
    challenge.parent.mkdir(parents=True, exist_ok=True)
    challenge.parent.chmod(0o755)
    challenge.write_text(token)
    challenge.chmod(0o644)
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for host in [DOMAIN, 'www.' + DOMAIN]:
            request = urllib.request.Request('http://127.0.0.1/.well-known/acme-challenge/' + token,
                                             headers={'Host': host})
            for attempt in range(15):
                try:
                    with opener.open(request, timeout=10) as response:
                        if response.read().decode() != token:
                            raise RuntimeError('Challenge route returned unexpected content: ' + host)
                    break
                except OSError:
                    if attempt == 14:
                        raise
                    time.sleep(1)
            print('PASS HTTP certificate challenge route:', host, flush=True)
    finally:
        challenge.unlink(missing_ok=True)
    print('Prepared. Request the certificate, then run this script with https.', flush=True)


def enable_https():
    for name in ['fullchain.pem', 'privkey.pem']:
        if not (INGRESS / 'letsencrypt/live' / DOMAIN / name).exists():
            raise RuntimeError('Certificate is missing; complete Certbot first.')
    previous = SITE.read_text()
    SITE.write_text(config(True))
    try:
        run(['docker', 'exec', PROXY, 'nginx', '-t'])
    except Exception:
        SITE.write_text(previous)
        raise
    run(['docker', 'exec', PROXY, 'nginx', '-s', 'reload'])
    for host in [DOMAIN, 'www.' + DOMAIN]:
        status = output(['curl', '--fail', '--silent', '--show-error', '--retry', '8',
                         '--retry-all-errors', '--retry-delay', '1', '--max-time', '15', '--noproxy', '*', '--output', '/dev/null',
                         '--write-out', '%{http_code}', '--resolve', host + ':443:127.0.0.1',
                         'https://' + host + '/accounts/login/'])
        if status != '200':
            raise RuntimeError(f'Unexpected HTTPS login status for {host}: {status}')
        print('PASS HTTPS login, certificate validated:', host, status, flush=True)
    cron = Path('/etc/cron.d/sme-companion-certificate')
    cron.write_text('SHELL=/bin/sh\nPATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin\n'
                    '23 2,14 * * * root /usr/bin/python3 /opt/sme-companion/deploy/configure_domain.py renew '
                    '>> /var/log/sme-companion-certificate.log 2>&1\n')
    cron.chmod(0o644)
    run(['systemctl', 'enable', '--now', 'cron'])
    print('SME Companion is available at https://' + DOMAIN, flush=True)


def certbot(*args):
    # Webroot validation uses the running Nginx instance; no host port published.
    return ['docker', 'run', '--rm',
            '-v', str(INGRESS / 'letsencrypt') + ':/etc/letsencrypt',
            '-v', str(INGRESS / 'acme') + ':/var/www/certbot',
            'certbot/certbot', *args]


def certificate(email):
    if not email or '@' not in email:
        raise RuntimeError('Provide --email with your certificate contact email.')
    run(certbot('certonly', '--webroot', '-w', '/var/www/certbot', '--non-interactive',
                '--agree-tos', '--email', email, '--cert-name', DOMAIN,
                '-d', DOMAIN, '-d', 'www.' + DOMAIN))


def renew():
    run(certbot('renew', '--cert-name', DOMAIN, '--quiet', '--non-interactive'))
    run(['docker', 'exec', PROXY, 'nginx', '-t'])
    run(['docker', 'exec', PROXY, 'nginx', '-s', 'reload'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('step', choices=['prepare', 'certificate', 'https', 'renew'])
    parser.add_argument('--email')
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error('Run as root on the VPS.')
    try:
        with (ROOT / '.deploy.lock').open('w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if args.step == 'prepare':
                prepare()
            elif args.step == 'certificate':
                certificate(args.email)
            elif args.step == 'https':
                enable_https()
            else:
                renew()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print('SME setup stopped:', exc, file=sys.stderr)
        sys.exit(1)
