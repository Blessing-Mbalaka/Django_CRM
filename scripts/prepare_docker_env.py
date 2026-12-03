"""Create private Docker settings once; preserve existing secrets on reruns."""
import os
import secrets
from pathlib import Path
import environ
from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[1]
target = ROOT / '.env.production'
if target.exists():
    print('Existing .env.production preserved. Review it privately before deployment.')
    raise SystemExit(0)
env = environ.Env()
environ.Env.read_env(ROOT / '.env')
values = {
    'SECRET_KEY': secrets.token_urlsafe(64), 'DEBUG':'False',
    'ALLOWED_HOSTS':'sme-companion.co.za,localhost,127.0.0.1',
    'PUBLIC_APP_URL':'https://sme-companion.co.za',
    'CSRF_TRUSTED_ORIGINS':'https://sme-companion.co.za',
    'POSTGRES_USER':'sme', 'POSTGRES_DB':'sme_companion', 'POSTGRES_PASSWORD':secrets.token_hex(32),
    'APP_BIND_PORT':'8087', 'MEDIA_STORAGE':'s3', 'S3_BUCKET':'sme-companion',
    'S3_ENDPOINT_URL':'http://garage:3900', 'S3_REGION':'garage',
    'S3_ACCESS_KEY_ID':'GK'+secrets.token_hex(16), 'S3_SECRET_ACCESS_KEY':secrets.token_hex(32),
    'GARAGE_RPC_SECRET':secrets.token_hex(32), 'GARAGE_ADMIN_TOKEN':secrets.token_hex(32),
    'EMAIL_DELIVERY_ASYNC':'True', 'COMPANY_INTEGRATIONS_UI_ENABLED':'False',
    'COMPANY_INTEGRATION_ENCRYPTION_KEY':env('COMPANY_INTEGRATION_ENCRYPTION_KEY',default='') or Fernet.generate_key().decode(),
}
for key, fallback in {'EMAIL_BACKEND':'django.core.mail.backends.smtp.EmailBackend','EMAIL_HOST':'',
    'EMAIL_PORT':'587','EMAIL_HOST_USER':'','EMAIL_HOST_PASSWORD':'','EMAIL_USE_TLS':'True',
    'EMAIL_USE_SSL':'False','EMAIL_TIMEOUT':'10','DEFAULT_FROM_EMAIL':'SME Companion <noreply@example.com>',
    'TRANSACTIONAL_EMAILS_ENABLED':'True'}.items():
    values[key] = env(key, default=fallback)
# Compose's single-quoted env syntax keeps literal dollar signs in SMTP passwords.
def quoted(value):
    return "'" + str(value).replace('\\','\\\\').replace("'", "\\'") + "'"
fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as output:
    output.write('\n'.join(f'{key}={quoted(value)}' for key,value in values.items())+'\n')
print('Created private .env.production with unique app, database and Garage credentials.')
print('Copied current SMTP configuration; no credentials were printed. Confirm the sender before a live email test.')
