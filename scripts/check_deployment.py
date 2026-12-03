"""Read-only local deployment checks. Prints status, never secret values."""
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ['DJANGO_SETTINGS_MODULE'] = 'jbs_crm.settings.production'

import django
django.setup()

from django.conf import settings
from django.core.checks import run_checks
from django.db import connection
from django.db.migrations.executor import MigrationExecutor


if __name__ == '__main__':
    failures = []
    for issue in run_checks(include_deployment_checks=True):
        if issue.id not in settings.SILENCED_SYSTEM_CHECKS:
            print(f'{issue.id}: {issue.msg}', flush=True)
            failures.append(issue.id)

    origin = urlsplit(settings.PUBLIC_APP_URL)
    checks = {
        'Public HTTPS origin configured': origin.scheme == 'https' and bool(origin.hostname) and origin.hostname not in ('localhost', '127.0.0.1'),
        'Public allowed host configured': any(host not in ('localhost', '127.0.0.1', 'testserver', '*') for host in settings.ALLOWED_HOSTS),
        'SMTP backend selected': settings.EMAIL_BACKEND == 'django.core.mail.backends.smtp.EmailBackend',
        'SMTP host and sender configured': bool(settings.EMAIL_HOST) and 'example.' not in settings.DEFAULT_FROM_EMAIL,
        'Production debug disabled': not settings.DEBUG,
        'Secure session cookies enabled': settings.SESSION_COOKIE_SECURE,
        'Transactional notifications enabled': settings.TRANSACTIONAL_EMAILS_ENABLED,
    }
    executor = MigrationExecutor(connection)
    pending = executor.migration_plan(executor.loader.graph.leaf_nodes())
    checks['Database migrations applied'] = not pending
    for label, passed in checks.items():
        print(f'{"PASS" if passed else "ACTION REQUIRED"}: {label}', flush=True)
        if not passed:
            failures.append(label)
    print(f'Database engine: {connection.vendor}', flush=True)
    print('External SMTP delivery, live API access and reverse proxy are not tested by this script.', flush=True)
    sys.exit(1 if failures else 0)
