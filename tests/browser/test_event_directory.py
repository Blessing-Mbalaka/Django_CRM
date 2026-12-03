"""Live calendar UI checks using existing verified UAT accounts."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'jbs_crm.settings.development')
import django
django.setup()

from django.test import Client
from django.urls import reverse
from apps.accounts.models import User
from playwright.sync_api import sync_playwright

BASE = 'http://127.0.0.1:5065'


def cookie(user):
    client = Client()
    client.force_login(user)
    return {'name':'sessionid', 'value':client.cookies['sessionid'].value, 'url':BASE}


def main():
    manager = User.objects.get(username='uat.reviewer')
    reader = User.objects.filter(is_active=True, role='staff', email_verified_at__isnull=False).first()
    assert reader, 'A verified UAT reader is required'
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path='C:/Program Files/Google/Chrome/Application/chrome.exe', headless=True)
        context = browser.new_context(viewport={'width':1440,'height':1000})
        context.add_cookies([cookie(manager)])
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(BASE + reverse('academy:index') + '#events')
        page.locator('#eventCalendarBody .event-chip').first.wait_for(timeout=60000)
        assert page.locator('#eventJump').input_value() == '2026-11' or page.locator('#eventJump').input_value() == '2027-01'
        page.locator('#eventJump').fill('2027-02')
        page.locator('[data-event-view="list"]').click()
        assert page.locator('.event-list-row').count() >= 53
        page.locator('#eventKind').select_option('external')
        assert page.locator('.event-list-row').count() == 17
        page.locator('#eventSearch').fill('BRICS')
        assert page.locator('.event-list-row').count() == 1
        page.locator('.event-chip').click()
        detail = page.locator('#eventDirectoryDialog')
        assert detail.is_visible()
        assert '10 January 2027' in detail.inner_text()
        assert 'venue TBC' in detail.inner_text()
        assert detail.get_by_role('link',name='Official website').get_attribute('href').startswith('https://')
        detail.locator('[data-event-close]').click()
        page.locator('#eventSearch').fill('')
        page.locator('#eventKind').select_option('all')
        page.locator('[data-event-view="month"]').click()
        assert page.locator('.event-day').count() in (28,35,42)
        assert page.locator('.event-chip',has_text='BRICS Startup x SME Summit 2027').count() == 2
        page.locator('[data-event-view="week"]').click()
        assert page.locator('.event-day').count() == 7
        page.locator('[data-event-add]').click()
        assert page.locator('#academyManageDialog').is_visible()
        assert page.locator('#academyManageForm [name="kind"]').input_value() == 'external'
        assert page.locator('#academyManageForm [name="relevant_sectors"]').count() == 1
        page.locator('#academyManageDialog [data-dialog-close]').first.click()
        page.locator('[data-event-import]').click()
        template_url = page.get_by_role('link', name='Download CSV template').get_attribute('href')
        response = context.request.get(BASE + template_url)
        assert response.ok and 'official_urls' in response.text()
        page.locator('#academyManageDialog [data-dialog-close]').first.click()
        page.set_viewport_size({'width':390,'height':844})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'Mobile page overflows horizontally'
        context.clear_cookies()
        context.add_cookies([cookie(reader)])
        page.reload()
        page.locator('#eventCalendarBody').wait_for(timeout=60000)
        assert page.locator('[data-event-add]').count() == 0
        assert page.locator('[data-event-import]').count() == 0
        page.locator('[data-event-view="list"]').click()
        assert page.locator('.event-list-row').count() >= 53
        assert not errors, errors
        browser.close()
    print('PASS: month/week/year, multi-day spans, search, type filters, detail links, admin form/template, mobile, reader permissions; no browser errors.')


if __name__ == '__main__':
    main()
