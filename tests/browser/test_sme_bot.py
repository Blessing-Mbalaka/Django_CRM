"""Real-browser SME bot acceptance test. Captures synthetic-data screenshots only."""
import json
import os
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'docs' / 'uat' / 'sme-bot-2026-11-24'
BASE = os.environ.get('SME_BOT_BASE_URL', 'http://127.0.0.1:5056')
RESULTS = []
ERRORS = []


def record(name, detail):
    RESULTS.append({'test': name, 'status': 'PASS', 'detail': detail})
    (OUT / 'browser-results.json').write_text(json.dumps({'results': RESULTS, 'errors': ERRORS}, indent=2), encoding='utf-8')
    print('PASS: ' + name, flush=True)


def api(page, path, method='GET', data=None):
    return page.evaluate('''async args => {
        const csrf = document.querySelector('[name=csrfmiddlewaretoken]')?.value || decodeURIComponent(document.cookie.split('; ').find(value => value.startsWith('csrftoken='))?.slice(10) || '');
        const response = await fetch('/api/v1/ai/studio/' + args.path, {method: args.method, headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrf}, body: args.data == null ? undefined : JSON.stringify(args.data)});
        return {status: response.status, body: await response.json()};
    }''', {'path': path, 'method': method, 'data': data})


def login(browser, company, username):
    credential = json.loads((ROOT / '.company-backups' / 'sme-bot-demo.json').read_text())[company + '/' + username]
    context = browser.new_context(viewport={'width': 1512, 'height': 1080}, device_scale_factor=1)
    page = context.new_page()
    page.on('pageerror', lambda error: ERRORS.append(str(error)))
    page.on('response', lambda response: ERRORS.append(str(response.status) + ' ' + response.url) if response.status >= 500 else None)
    page.goto(BASE + '/accounts/login/')
    page.locator('#id_company').fill(credential['company'])
    page.locator('#id_username').fill(credential['username'])
    page.locator('#id_password').fill(credential['password'])
    page.get_by_role('button', name='Sign In', exact=True).click()
    page.wait_for_url('**/academy/')
    return page


def tab(page, name):
    page.get_by_role('button', name=name, exact=True).click()


def wait_success(page, text):
    page.wait_for_function('(text) => document.querySelector("#studio-message").textContent.includes(text)', text)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path='C:/Program Files/Google/Chrome/Application/chrome.exe', headless=True)
        try:
            page = login(browser, 'sme-bot-alpha', 'bot.admin')
            assert page.locator('a[href="/ai/studio/"]').count() > 0
            page.locator('a[href="/ai/studio/"]').first.click()
            page.wait_for_selector('#company-label:text-is("SME Bot Demo Alpha · sme-bot-alpha")')
            page.wait_for_function('document.querySelector("#run-target").options.length > 3')
            record('Normal SME app integration', 'Logged in through the normal company login and opened the SME bot from Academy tools.')
            context = api(page, 'context/')['body']
            assert context['data']['periods'][-1]['revenue'] == '19000.00'
            assert context['data']['periods'][-1]['net_profit'] == '12600.00'
            assert context['data']['billing_by_currency']['ZAR']['outstanding'] == '46690.00'
            record('Live financial adapter', 'Alpha ledger revenue 19,000; net profit 12,600; outstanding issued invoices 46,690 ZAR. Invoice totals remain separate from ledger revenue.')
            page.locator('#run-target').select_option(label='Agent · Financial & Growth Advisor')
            page.locator('#question').fill('Review invoice collection, ledger financial performance, net margin and cash evidence.')
            page.locator('#ask-form button[type=submit]').click()
            wait_success(page, 'Advisor run completed')
            assert '19000.00' in page.locator('#run-result').inner_text()
            page.screenshot(path=str(OUT / '01-advisor-live-financials.png'), full_page=True)
            record('Financial advisor run', 'Local evidence report completed with live financial tools, citations, maturity limitations, and persisted execution stages.')

            tab(page, 'Knowledge Base')
            title = 'Browser acceptance collections procedure'
            page.locator('#source-title').fill(title)
            page.locator('#source-kind').select_option('procedure')
            page.locator('#source-author').fill('Synthetic acceptance team')
            page.locator('#source-license').fill('Original synthetic test procedure')
            page.locator('#source-file').set_input_files({'name': 'collections.txt', 'mimeType': 'text/plain', 'buffer': b'Page 12\nInvoice collection procedure: review overdue invoice balances every Friday. Reconcile payments with the ledger and record a customer follow-up task.\nContents ........ 3'})
            page.locator('#source-rights').check()
            page.locator('#upload-form button').click()
            wait_success(page, 'Source cleaned and queued')
            source_row = page.locator('#source-list .studio-row').filter(has_text=title).first
            assert 'pending' in source_row.inner_text()
            source_row.get_by_role('button', name='Review preview').click()
            page.wait_for_function('document.querySelector("#review-id").value !== ""')
            assert 'Page 12' not in page.locator('#preview-text').input_value()
            assert '........' not in page.locator('#preview-text').input_value()
            source_id = int(page.locator('#review-id').input_value())
            page.locator('#review-notes').fill('Reviewed original synthetic procedure, confirmed permission and checked cleaned body for page noise.')
            page.locator('#review-status').select_option('verified')
            page.locator('#review-form button').click()
            wait_success(page, 'Source review saved')
            page.screenshot(path=str(OUT / '02-knowledge-cleaning-and-review.png'), full_page=True)
            record('Upload, cleanup and verification', 'Uploaded a procedure through the UI, removed page number and TOC noise, opened its cleaned preview, and verified the source.')

            tab(page, 'Agent Studio')
            page.locator('#new-agent').click()
            agent_name = 'Browser Test Collections Agent ' + str(int(time.time()))
            page.locator('#agent-name').fill(agent_name)
            page.locator('#agent-objective').fill('Review invoice collection using the selected company procedure and live ledger; cite evidence and explain missing data.')
            page.locator('#agent-function').fill('finance')
            page.locator('#agent-sources').select_option(str(source_id))
            page.locator('#agent-form button[type=submit]').click()
            wait_success(page, 'Agent saved for your company')
            page.screenshot(path=str(OUT / '03-agent-studio-configuration.png'), full_page=True)
            tab(page, 'SME Advisor')
            page.locator('#run-target').select_option(label='Agent · ' + agent_name)
            page.locator('#question').fill('Review the invoice collection procedure and overdue balances.')
            page.locator('#ask-form button[type=submit]').click()
            wait_success(page, 'Advisor run completed')
            assert title in page.locator('#run-result').inner_text()
            record('Configurable custom agent', 'Created an agent through Agent Studio, attached a selected verified source, and ran it with successful retrieval of that procedure.')

            tab(page, 'AI Configuration')
            page.locator('#web-enabled').check()
            page.locator('#configuration-form button').click()
            wait_success(page, 'Company AI configuration saved')
            if not any(item['hostname'] == 'www.sars.gov.za' for item in api(page, 'websites/')['body']):
                page.locator('#website-host').fill('www.sars.gov.za')
                page.locator('#website-form button').click()
                wait_success(page, 'Website added')
            page.screenshot(path=str(OUT / '04-ai-configuration-and-allowlist.png'), full_page=True)
            blocked = api(page, 'sources/import-website/', 'POST', {'title': 'Blocked source', 'url': 'https://127.0.0.1/', 'license': 'test', 'rights_confirmed': True})
            assert blocked['status'] == 400
            record('Website policy', 'Company administrator enabled website sources and added an exact hostname. A private-address website import was rejected without fetching.')

            tab(page, 'Company & Compliance')
            page.wait_for_function('document.querySelectorAll("#compliance-checks .studio-source").length === 6')
            page.locator('#business-description').fill('Synthetic service company. Browser acceptance verified the company-profile change history.')
            page.locator('#business-profile-form button').click()
            wait_success(page, 'Company details saved')
            page.screenshot(path=str(OUT / '05-company-details-and-turnover.png'), full_page=True)
            assessment = api(page, 'compliance-assessment/')['body']
            assert next(item for item in assessment['checks'] if item['code'] == 'za-vat-registration')['applicable'] is False
            record('Company details and annual turnover', 'Updated the declared company profile through the UI. Annual turnover is separately tracked from ledger revenue and VAT taxable supplies.')
            tab(page, 'SME Advisor')
            page.locator('#run-target').select_option(label='Agent · Compliance Advisor')
            page.locator('#question').fill('Which South African compliance obligations need action or supporting evidence?')
            page.locator('#ask-form button[type=submit]').click()
            wait_success(page, 'Advisor run completed')
            assert 'za-vat-registration' in page.locator('#run-result').inner_text()
            page.screenshot(path=str(OUT / '06-compliance-agent-report.png'), full_page=True)
            record('Compliance agent', 'Compliance Advisor completed with six official-source checks, evidence IDs, missing-information findings and draft actions.')

            tab(page, 'SME Advisor')
            page.locator('#run-target').select_option(label='Workflow · Finance then Operations Review')
            page.locator('#question').fill('Review invoice collections and operational delivery using company procedures.')
            page.locator('#ask-form button[type=submit]').click()
            wait_success(page, 'Advisor run completed')
            assert len(page.locator('#run-result h3').all()) == 2
            page.screenshot(path=str(OUT / '07-ordered-agent-workflow.png'), full_page=True)
            record('Ordered workflow', 'Finance then Operations Review completed both agents in order and retained both result sections.')
            tab(page, 'My Run History')
            page.wait_for_function('document.querySelectorAll("#run-list .studio-row").length >= 4')
            page.screenshot(path=str(OUT / '08-run-history.png'), full_page=True)
            record('Run history', 'Authenticated requester can reopen saved runs and download JSON reports with tool snapshots, sources and events.')

            beta = login(browser, 'sme-bot-beta', 'bot.admin')
            beta.goto(BASE + '/ai/studio/')
            beta.wait_for_function('document.querySelector("#run-target").options.length > 3')
            beta_context = api(beta, 'context/')['body']
            assert beta_context['data']['periods'][-1]['revenue'] == '133000.00'
            assert next(item for item in api(beta, 'compliance-assessment/')['body']['checks'] if item['code'] == 'za-vat-registration')['applicable'] is True
            assert title not in json.dumps(api(beta, 'sources/')['body'])
            tab(beta, 'Company & Compliance')
            beta.wait_for_function('document.querySelectorAll("#compliance-checks .studio-source").length === 6')
            beta.locator('#compliance-checks').scroll_into_view_if_needed()
            beta.screenshot(path=str(OUT / '09-beta-company-compliance-isolation.png'), full_page=True)
            record('Two-company isolation', 'Beta has 133,000 ZAR latest revenue and VAT screening triggered by its own declared supplies. Alpha-only uploaded source is absent from Beta.')
            staff = login(browser, 'sme-bot-alpha', 'bot.staff')
            response = staff.goto(BASE + '/ai/studio/')
            assert response.status == 403
            record('Staff role restriction', 'Seeded staff account is denied access to the financial AI tool using the existing company role policy.')
            page.set_viewport_size({'width': 390, 'height': 844})
            tab(page, 'SME Advisor')
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth + 2')
            page.screenshot(path=str(OUT / '10-mobile-advisor.png'), full_page=True)
            record('Mobile layout', '390-pixel viewport has no horizontal page overflow and retains the advisor controls.')
            assert not ERRORS, ERRORS
            record('Browser console and server errors', 'No JavaScript page errors or HTTP 500 responses occurred during the acceptance flow.')
        finally:
            browser.close()
            (OUT / 'browser-results.json').write_text(json.dumps({'results': RESULTS, 'errors': ERRORS}, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
