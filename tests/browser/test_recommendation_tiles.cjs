/* Real Django-rendered fixtures from the opt-in isolated recommendation test.
   Run the Python fixture test first, then node tests/browser/test_recommendation_tiles.cjs. */
const {chromium} = require('../../.demo-venv/Lib/site-packages/playwright/driver/package');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const fixture = JSON.parse(fs.readFileSync(process.argv[2] || path.join(os.tmpdir(), 'sme-recommendation-pages.json'), 'utf8'));
const screenshots = process.env.SME_RECOMMENDATION_SCREENSHOTS || os.tmpdir();
fs.mkdirSync(screenshots, {recursive:true});
const types = {'.css':'text/css', '.js':'text/javascript', '.svg':'image/svg+xml', '.png':'image/png'};

(async () => {
  const browser = await chromium.launch({headless:true, executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe'});
  try {
    const context = await browser.newContext();
    let viewedRequests = 0;
    await context.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (url.hostname !== 'sme.test') return route.abort();
      if (url.pathname === `/academy/funding/${fixture.opportunity_id}/viewed/`) {
        assert.equal(route.request().method(), 'POST');
        assert(route.request().headers()['x-csrftoken']);
        viewedRequests++;
        return route.fulfill({json:{opportunity_id:fixture.opportunity_id, unread_count:0}});
      }
      const html = fixture.pages[url.pathname + url.search];
      if (html) return route.fulfill({body:html, contentType:'text/html'});
      if (url.pathname.startsWith('/static/')) {
        const file = path.resolve(root, '.' + decodeURIComponent(url.pathname));
        if (file.startsWith(path.join(root, 'static') + path.sep) && fs.existsSync(file)) {
          return route.fulfill({body:fs.readFileSync(file), contentType:types[path.extname(file)] || 'application/octet-stream'});
        }
      }
      return route.fulfill({status:404, body:'Not found'});
    });
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(String(error)));
    for (const width of [1440, 390]) {
      await page.setViewportSize({width, height:900});
      await page.goto('http://sme.test/academy/mentors/');
      const trigger = page.getByRole('button', {name:'View details for Nomsa Dube'});
      await trigger.click();
      const dialog = page.locator(`#mentor-details-${fixture.mentor_id}`);
      assert(await dialog.isVisible());
      assert((await dialog.innerText()).includes('Finance and business coaching.'));
      const bounds = await dialog.boundingBox();
      assert(bounds.x >= 0 && bounds.x + bounds.width <= width);
      await page.screenshot({path:path.join(screenshots, `sme-mentor-dialog-${width}.png`)});
      await page.keyboard.press('Escape');
      assert(!await dialog.isVisible());
      assert(await trigger.evaluate(element => element === document.activeElement));
      await trigger.click();
      await dialog.getByRole('button', {name:'Close mentor details'}).click();
      assert(!await dialog.isVisible());
      await trigger.click();
      await page.mouse.click(2, 2);
      assert(!await dialog.isVisible());
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      await page.screenshot({path:path.join(screenshots, `sme-mentors-${width}.png`)});
      await page.goto('http://sme.test/academy/funding/');
      assert.equal(await page.locator('.funding-card').count(), 1);
      assert.equal(await page.locator('.funding-table').isVisible(), width > 620);
      assert.equal(await page.locator('.funding-grid').isVisible(), width <= 620);
      assert.equal(await page.locator(`[data-funding-view-link="${width > 620 ? 'table' : 'tiles'}"]`).getAttribute('aria-current'), 'page');
      const before = viewedRequests;
      await page.locator('.funding-bell').click();
      assert(await page.locator('.funding-notification-menu').isVisible());
      assert.equal(viewedRequests, before, 'Opening the bell must not clear unread items');
      const menuBounds = await page.locator('.funding-notification-menu').boundingBox();
      assert(menuBounds.x >= 0 && menuBounds.x + menuBounds.width <= width);
      await page.keyboard.press('Escape');
      await page.screenshot({path:path.join(screenshots, `sme-funding-${width}.png`)});
      await page.getByRole('link', {name:'Browse tender table'}).click();
      assert(await page.locator('.funding-table').isVisible());
      assert.equal(await page.locator('#funding-type').inputValue(), 'tender');
      assert(await page.locator('.funding-table [data-funding-new]').isVisible());
      await page.locator('.funding-table').getByText('View details', {exact:true}).click();
      await page.waitForFunction(() => document.querySelector('.funding-notification-count').hidden);
      assert.equal(viewedRequests, before + 1);
      assert(!await page.locator('.funding-table [data-funding-new]').isVisible());
      assert(await page.locator('.notice-description details').evaluate(element => element.open));
      assert((await page.locator('.notice-description').innerText()).includes('Support for growing businesses.'));
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      await page.screenshot({path:path.join(screenshots, `sme-tenders-${width}.png`)});
      await page.getByRole('link', {name:'Tiles', exact:true}).click();
      assert.equal(await page.locator('.funding-card').count(), 1);
      assert(page.url().includes('view=tiles') && page.url().includes('type=tender'));
      assert(await page.locator('.funding-grid').isVisible());
      assert(!await page.locator('.funding-table').isVisible());
      await page.locator('.funding-card').getByRole('link', {name:'View details', exact:true}).click();
      assert(page.url().endsWith(fixture.detail_url));
      assert(!await page.locator('.funding-notification-count').isVisible());
    }
    assert.deepEqual(errors, []);
    console.log('PASS: Desktop table/mobile tiles defaults, both toggles, unread badges, header bell, read updates, mentor dialogs and mobile containment.');
    console.log('Screenshots: ' + screenshots);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
