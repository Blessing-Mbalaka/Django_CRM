// Offline browser regression: no Django login, server, SMTP or public API calls.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root = path.resolve(__dirname, '../..');
let browserAPI;
try { browserAPI = require('playwright'); }
catch { browserAPI = require(path.join(root, '.demo-venv/Lib/site-packages/playwright/driver/package')); }
const origin = 'http://calendar.test';
const programme = JSON.parse(fs.readFileSync(path.join(root, 'apps/academy/data/programme_events_2027.json'), 'utf8'))
  .map((event, index) => ({...event, slug: 'programme-'+index}));
const initial = [1,2].map(index => ({slug:'fixture-2026-'+index, title:'Fixture 2026 event '+index,
  starts_at:'2026-12-08T08:00:00Z', ends_at:null, kind:'external', all_day:false}));
let records = [...initial, ...programme];
const css = fs.readFileSync(path.join(root, 'static/sme/academy/css/event-calendar.css'), 'utf8');

async function main() {
  const executablePath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE || 'C:/Program Files/Google/Chrome/Application/chrome.exe';
  const browser = await browserAPI.chromium.launch({headless:true, executablePath});
  try {
    const context = await browser.newContext({viewport:{width:1440,height:1000}});
    const page = await context.newPage();
    const errors = [];
    const apiPages = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin) return route.abort();
      if (url.pathname === '/') return route.fulfill({contentType:'text/html',body:
        '<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><style>*{box-sizing:border-box}body{margin:16px;font:16px Arial}.panel{padding:16px}.btn{padding:8px}'+css+'</style><main id="calendar"></main>'});
      if (url.pathname === '/api/events/') {
        const number = Number(url.searchParams.get('page') || 1);
        apiPages.push(number);
        return route.fulfill({json:{count:records.length,
          results:number===1?records.slice(0,2):records.slice(2),
          next:number===1?origin+'/api/events/?page=2':null}});
      }
      return route.fulfill({status:404,body:'Not found'});
    });
    await page.goto(origin);
    await page.addScriptTag({path:path.join(root, 'static/sme/academy/js/event-calendar.js')});
    await page.evaluate(({initial,origin}) => {
      window.ACADEMY_API = {events:origin+'/api/events/'};
      window.AcademyAdmin = {canManage:false};
      document.getElementById('calendar').innerHTML = window.EventDirectory.markup();
      window.EventDirectory.mount(initial);
    }, {initial,origin});
    await page.waitForFunction(() => document.querySelector('[data-event-kind="milestone"] strong')?.textContent==='19');
    assert.deepEqual(apiPages, [1,2], 'All API pages must load');
    await page.locator('[data-event-view="list"]').click();
    assert.equal(await page.locator('.event-list-row').count(), 55, 'Default year list must include all years');
    assert.equal(await page.locator('#eventYear').inputValue(), 'all');
    await page.locator('#eventYear').selectOption('2026');
    assert.equal(await page.locator('.event-list-row').count(), 2);
    await page.locator('#eventYear').selectOption('2027');
    assert.equal(await page.locator('.event-list-row').count(), 53);
    for (const [kind,count] of [['external',17],['internal',17],['milestone',19]]) {
      await page.locator('#eventKind').selectOption(kind);
      assert.equal(await page.locator('.event-list-row').count(), count, kind+' count');
    }
    await page.locator('#eventKind').selectOption('external');
    await page.locator('#eventSearch').fill('BRICS');
    assert.equal(await page.locator('.event-list-row').count(), 1);
    await page.locator('[data-event-show-all]').click();
    assert.equal(await page.locator('.event-list-row').count(), 55);
    assert.equal(await page.locator('#eventSearch').inputValue(), '');
    assert.equal(await page.locator('#eventKind').inputValue(), 'all');
    await page.locator('#eventYear').selectOption('2026');
    await page.locator('[data-event-move="1"]').click();
    assert.equal(await page.locator('#eventYear').inputValue(), '2027');
    assert.equal(await page.locator('.event-list-row').count(), 53);
    await page.locator('#eventJump').fill('2027-02');
    await page.locator('[data-event-view="month"]').click();
    assert.ok([28,35,42].includes(await page.locator('.event-day').count()));
    assert.ok(await page.locator('.event-chip').count()>0);
    await page.locator('[data-event-view="week"]').click();
    assert.equal(await page.locator('.event-day').count(), 7);

    records = [...records, {slug:'cross-year', title:'Cross-year programme', kind:'internal', all_day:true,
      starts_at:'2026-12-31T21:00:00Z',ends_at:'2027-01-02T21:00:00Z'}];
    await page.evaluate(events => window.EventDirectory.mount(events), records);
    await page.locator('[data-event-show-all]').click();
    assert.equal(await page.locator('.event-list-row').count(), 56);
    await page.locator('#eventYear').selectOption('2027');
    assert.equal(await page.locator('.event-list-row').count(), 54, 'Include events spanning into the selected year');
    await page.locator('#eventYear').selectOption('2026');
    assert.equal(await page.locator('.event-list-row').count(), 3);
    await page.setViewportSize({width:390,height:844});
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth<=innerWidth), 'Mobile layout must fit');
    assert.deepEqual(errors, []);
    console.log('PASS: all 55 events; 2026/2027 selection; type filters 17/17/19; search/reset; pagination; month/week; cross-year events; mobile layout; no JavaScript errors.');
  } finally { await browser.close(); }
}
main().catch(error => {console.error(error);process.exitCode=1;});
