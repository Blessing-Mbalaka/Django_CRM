"""Read-only browser checks with in-process Django responses by default.

Run with the same Python environment as Django:
    python tests/browser/test_mentor_matching.py
Set MENTOR_TEST_URL to use a running server instead.
GPS uses a synthetic position; no signup is submitted.
"""
import os
import sys
import mimetypes
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect


def main():
    origin = os.environ.get('MENTOR_TEST_URL', 'http://localhost')
    cached_pages = {}
    django_client = None
    if 'MENTOR_TEST_URL' not in os.environ:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'jbs_crm.settings.development')
        import django
        django.setup()
        from django.test import Client
        from django.contrib.staticfiles import finders
        from django.db import transaction
        from apps.accounts.models import User
        from apps.accounts.test_helpers import verified_user
        from apps.companies.models import Company
        from apps.companies.tenancy import company_context
        from uuid import uuid4
        django_client = Client(HTTP_HOST='localhost')
        for path in ('/accounts/register/', '/accounts/mentors/register/', '/accounts/login/',
                     '/accounts/password-reset/', '/accounts/verification-required/'):
            response = django_client.get(path)
            cached_pages[path] = (response.status_code, bytes(response.content), 'text/html')
        # Render with a synthetic administrator in a rolled-back transaction;
        # no live account, verification setting, invitation or session is kept.
        company = Company.objects.filter(is_original=True, is_active=True).first()
        assert company is not None, 'An active platform workspace is required.'
        with transaction.atomic(), company_context(company):
            user = verified_user(User.objects, username='browser-'+uuid4().hex, role='admin')
            django_client.force_login(user)
            for path in ('/academy/funding/', '/academy/mentors/'):
                response = django_client.get(path)
                cached_pages[path] = (response.status_code, bytes(response.content), 'text/html')
            django_client.logout()
            from apps.accounts.company_login import SESSION_KEY
            from django.utils import timezone
            second_company = Company.objects.create(name='Browser second workspace', slug='browser-'+uuid4().hex)
            with company_context(second_company):
                second_user = verified_user(User.objects, username='browser-'+uuid4().hex)
            session = django_client.session
            session[SESSION_KEY] = {'expires': timezone.now().timestamp()+300,
                'accounts': {str(account.pk): account.get_session_auth_hash() for account in (user, second_user)}}
            session.save()
            response = django_client.get('/accounts/select-company/')
            cached_pages['/accounts/select-company/'] = (response.status_code, bytes(response.content), 'text/html')
            transaction.set_rollback(True)

        def serve(route):
            parsed = urlsplit(route.request.url)
            if parsed.hostname != 'localhost':
                return route.abort()
            if parsed.path in cached_pages:
                status, body, content_type = cached_pages[parsed.path]
                return route.fulfill(status=status, body=body, content_type=content_type)
            if parsed.path.startswith('/static/'):
                found = finders.find(parsed.path.removeprefix('/static/'))
                if found:
                    return route.fulfill(body=Path(found).read_bytes(), content_type=mimetypes.guess_type(found)[0] or 'application/octet-stream')
            return route.fulfill(status=404, body='Not found')
    with sync_playwright() as playwright:
        executable = os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE')
        if not executable:
            for candidate in (r'C:\Program Files\Google\Chrome\Application\chrome.exe', r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'):
                if Path(candidate).exists():
                    executable = candidate
                    break
        browser = playwright.chromium.launch(headless=True, **({'executable_path': executable} if executable else {}))
        context = browser.new_context(permissions=['geolocation'], geolocation={'latitude': -25.86, 'longitude': 28.19})
        if cached_pages:
            context.route('**/*', serve)
        page = context.new_page()
        errors = []
        def track_error(error):
            errors.append(error)
        page.on('pageerror', track_error)
        for path in ('/accounts/login/', '/accounts/password-reset/', '/accounts/verification-required/', '/accounts/select-company/'):
            if path not in cached_pages:
                continue
            response = page.goto(origin+path, wait_until='domcontentloaded')
            assert response.status == 200, (path, response.status)
            assert page.locator('[name=company],[name=company_code]').count() == 0
            if path.endswith('/login/'):
                expect(page.get_by_label('Email address', exact=True)).to_be_visible()
                expect(page.get_by_label('Password', exact=True)).to_be_visible()
            if path.endswith('/select-company/'):
                assert page.locator('button[name=account]').count() == 2
            for width in (1280, 390):
                page.set_viewport_size({'width': width, 'height': 844})
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), f'{path} overflows at {width}px'
        page.set_viewport_size({'width': 1280, 'height': 900})
        for path in ('/accounts/register/', '/accounts/mentors/register/'):
            response = page.goto(origin+path, wait_until='domcontentloaded')
            assert response.status == 200, (path, response.status)
            expect(page.locator('#matching-location-map .leaflet-pane').first).to_be_attached()
            page.get_by_role('button', name='Use my current location').click()
            expect(page.locator('#id_latitude')).to_have_value('-25.860000')
            expect(page.locator('#id_longitude')).to_have_value('28.190000')
            expect(page.locator('#matching-gps-status')).to_contain_text('Location captured')
            page.get_by_role('button', name='Clear coordinates').click()
            expect(page.locator('#id_latitude')).to_have_value('')
            expect(page.locator('#id_longitude')).to_have_value('')
            page.locator('#matching-location-map').click(position={'x': 100, 'y': 100})
            expect(page.locator('#id_latitude')).not_to_have_value('')
            expect(page.locator('#id_longitude')).not_to_have_value('')
            page.set_viewport_size({'width': 390, 'height': 844})
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'Signup overflows on mobile'
            page.set_viewport_size({'width': 1280, 'height': 900})
        for path in ('/academy/funding/', '/academy/mentors/'):
            if path not in cached_pages:
                continue
            response = page.goto(origin+path, wait_until='domcontentloaded')
            assert response.status == 200, (path, response.status)
            if path.endswith('/funding/'):
                expect(page.get_by_label('Opportunity country')).to_be_visible()
                expect(page.get_by_label('Type', exact=True)).to_be_visible()
            for width in (1280, 390):
                page.set_viewport_size({'width': width, 'height': 844})
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), f'{path} overflows at {width}px'
        assert not errors, errors
        browser.close()
    print('PASS: email login, reset, verification and company picker desktop/mobile layouts; signup GPS capture, pin placement, clearing coordinates; directory layouts; no JavaScript errors. External CDN/map tiles are excluded in in-process mode.')


if __name__ == '__main__':
    main()
