"""Real browser acceptance against an isolated database and local static server.

Run explicitly: manage.py test apps.ai.test_page_bot_browser --noinput
"""
from pathlib import Path
import os
import tempfile
from unittest import skipUnless
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from apps.accounts.models import User
from apps.accounts.test_helpers import verified_user
from apps.companies.models import Company
from apps.ai.models import PageBot, AIJob
from functionalities.ai.jobs import process_one
from functionalities.ai.knowledge import ingest_source


@override_settings(ALLOWED_HOSTS=['localhost', '127.0.0.1', 'testserver'])
@skipUnless(os.environ.get('SME_BOT_BROWSER_TEST') == '1', 'Set SME_BOT_BROWSER_TEST=1 on a host that permits browser subprocesses and local sockets.')
class PageBotBrowserTests(StaticLiveServerTestCase):
    def test_desktop_mobile_and_cross_page_background_conversation(self):
        from playwright.sync_api import sync_playwright
        company = Company.objects.create(name='Browser Test Company', slug='page-bot-browser')
        user = verified_user(User.objects, company=company, username='browser-owner', role='admin')
        PageBot.objects.create(company=company, page='general', capabilities=['knowledge', 'profile'], generate_explanation=False)
        source = ingest_source(user, {'title':'Solar installation guide', 'kind':'procedure', 'license':'Test authored', 'rights_confirmed':True},
            [('text', 'Solar panel installation requires a site survey and trained installers. Check energy requirements first.')])
        source.status = 'verified'
        source.save()
        self.client.force_login(user)
        errors = []
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path='C:/Program Files/Google/Chrome/Application/chrome.exe', headless=True)
            try:
                context = browser.new_context(viewport={'width':1440, 'height':1000})
                context.add_cookies([{'name':'sessionid', 'value':self.client.cookies['sessionid'].value,
                    'url':self.live_server_url}])
                page = context.new_page()
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(self.live_server_url + '/accounting/')
                page.locator('#sme-bot-launch').wait_for(state='visible')
                page.locator('#sme-bot-launch').click()
                page.locator('#sme-bot-question').fill('How should we plan solar panel installation?')
                page.locator('#sme-bot-send').click()
                page.wait_for_function("document.querySelectorAll('.sme-bot-message.user').length === 1")
                self.assertEqual(AIJob.all_companies.get(kind='page_bot').status, 'queued')
                page.goto(self.live_server_url + '/academy/funding/')
                page.locator('#sme-bot-badge').wait_for(state='visible')
                self.assertTrue(process_one())
                page.goto(self.live_server_url + '/accounting/')
                page.wait_for_function("document.querySelector('#sme-bot-messages')?.textContent.includes('Here are the company records')")
                page.locator('#sme-bot-question').fill('What should we do next?')
                page.locator('#sme-bot-send').click()
                page.wait_for_function("document.querySelectorAll('.sme-bot-message.user').length === 2")
                self.assertTrue(process_one())
                page.wait_for_function("document.querySelectorAll('#sme-bot-messages details').length === 2", timeout=15000)
                page.locator('#sme-bot-new').click()
                self.assertEqual(page.locator('.sme-bot-message.user').count(), 0)
                page.locator('#sme-bot-history').select_option(index=1)
                page.wait_for_function("document.querySelectorAll('.sme-bot-message.user').length === 2")
                page.set_viewport_size({'width':390, 'height':844})
                box = page.locator('#sme-bot-panel').bounding_box()
                self.assertGreaterEqual(box['x'], 0)
                self.assertLessEqual(box['x'] + box['width'], 390)
                self.assertGreaterEqual(box['y'], 0)
                self.assertLessEqual(box['y'] + box['height'], 844)
                page.screenshot(path=str(Path(tempfile.gettempdir()) / 'sme-page-bot-mobile.png'))
                page.goto(self.live_server_url + '/ai/studio/')
                page.locator('a[data-bot-section="page-bots"]').click()
                page.wait_for_url('**/ai/studio/page-bots/')
                page.wait_for_function("document.querySelector('#pb-page')?.options.length > 3")
                page.locator('#pb-page').select_option('accounting')
                page.locator('#pb-name').fill('Accounting companion')
                page.get_by_role('button', name='Save assistant', exact=True).click()
                page.wait_for_function("document.querySelector('#page-bot-editor-status').textContent.includes('Assistant saved')")
                page.goto(self.live_server_url + '/accounting/')
                page.wait_for_function("document.querySelector('#sme-bot-name')?.textContent === 'Accounting companion'")
                self.assertEqual(errors, [])
            finally:
                browser.close()
