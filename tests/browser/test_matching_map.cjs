// Check the profile picker using the working Find SMEs tile provider.
// Tile images and GPS are mocked; no network request leaves the browser.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root = path.resolve(__dirname, '../..');
let browserAPI;
try { browserAPI = require('playwright'); }
catch { browserAPI = require(path.join(root,'.demo-venv/Lib/site-packages/playwright/driver/package')); }
const provider = 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}';
for (const file of ['static/sme/find_smes/explorer.js','static/sme/academy/js/matching-location.js']) {
  assert.ok(fs.readFileSync(path.join(root,file),'utf8').includes(provider), 'Both maps must use the same tile layer');
}

async function main() {
  const browser = await browserAPI.chromium.launch({headless:true, executablePath:
    process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE || 'C:/Program Files/Google/Chrome/Application/chrome.exe'});
  try {
    const context = await browser.newContext({viewport:{width:1000,height:900}, permissions:['geolocation'],
      geolocation:{latitude:-25.86,longitude:28.19,accuracy:12}});
    const page = await context.newPage();
    let failTiles = false;
    const errors=[], tileStatuses=[], requested=[], failedRequests=[];
    page.on('pageerror', error => errors.push(error.message));
    page.on('request', request => requested.push(request.url()));
    page.on('requestfailed', request => failedRequests.push({url:request.url(),reason:request.failure()?.errorText}));
    page.on('response', response => {
      if (new URL(response.url()).hostname==='server.arcgisonline.com') tileStatuses.push(response.status());
    });
    await page.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (url.hostname==='server.arcgisonline.com' && url.protocol==='https:') {
        return failTiles ? route.fulfill({status:403,body:'Blocked tile (test)'})
          : route.fulfill({contentType:'image/png',body:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aD1sAAAAASUVORK5CYII=','base64')});
      }
      if (url.origin!=='http://localhost') return route.abort();
      if (url.pathname==='/') return route.fulfill({contentType:'text/html',body:
        '<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">'+
        '<link rel="stylesheet" href="/static/vendor/leaflet/leaflet.css">'+
        '<style>*{box-sizing:border-box}body{font:16px Arial;margin:16px}input{max-width:100%}#matching-location-map{height:300px;max-width:700px;margin-top:12px}</style>'+
        '<label>Latitude<input id="id_latitude" type="number"></label><label>Longitude<input id="id_longitude" type="number"></label>'+
        '<p><button id="matching-gps">Use my current location</button><button id="matching-clear-location">Clear coordinates</button></p>'+
        '<p id="matching-gps-status" role="status"></p><p id="matching-map-status" role="status"></p><div id="matching-location-map"></div>'+
        '<script src="/static/vendor/leaflet/leaflet.js"></script><script src="/static/sme/academy/js/matching-location.js"></script>'});
      const files = {
        '/static/vendor/leaflet/leaflet.css':['static/vendor/leaflet/leaflet.css','text/css'],
        '/static/vendor/leaflet/leaflet.js':['static/vendor/leaflet/leaflet.js','application/javascript'],
        '/static/sme/academy/js/matching-location.js':['static/sme/academy/js/matching-location.js','application/javascript'],
      };
      let asset=files[url.pathname];
      if (url.pathname.startsWith('/static/vendor/leaflet/images/')) {
        const name=path.basename(url.pathname);
        if (['marker-icon.png','marker-icon-2x.png','marker-shadow.png'].includes(name)) asset=['static/vendor/leaflet/images/'+name,'image/png'];
      }
      if (asset) return route.fulfill({body:fs.readFileSync(path.join(root,asset[0])),contentType:asset[1]});
      return route.fulfill({status:404,body:'Not found'});
    });
    await page.goto('http://localhost/',{waitUntil:'domcontentloaded'});
    try { await page.locator('.leaflet-tile-loaded').first().waitFor({timeout:20000}); }
    catch (error) {
      console.error('Map diagnostics:',JSON.stringify({errors,tileStatuses,failedRequests:failedRequests.slice(0,3),
        status:await page.locator('#matching-map-status').textContent()}));
      throw error;
    }
    assert.ok(tileStatuses.includes(200), 'Mock imagery must load successfully');
    await page.locator('#matching-gps').click();
    await page.waitForFunction(() => document.getElementById('id_latitude').value==='-25.860000');
    assert.equal(await page.locator('#id_longitude').inputValue(),'28.190000');
    assert.equal(await page.locator('#matching-gps').isEnabled(),true);
    await page.locator('#matching-clear-location').click();
    assert.equal(await page.locator('#id_latitude').inputValue(),'');
    await page.locator('#matching-location-map').click({position:{x:150,y:150}});
    assert.ok(Number.isFinite(Number(await page.locator('#id_latitude').inputValue())));
    assert.notEqual(await page.locator('#id_longitude').inputValue(),'');

    await page.evaluate(() => Object.defineProperty(navigator,'geolocation',{configurable:true,value:{
      getCurrentPosition(success,error){error({code:1});}
    }}));
    await page.locator('#matching-gps').click();
    assert.match(await page.locator('#matching-gps-status').textContent(),/permission was denied/);
    assert.equal(await page.locator('#matching-gps').isEnabled(),true);
    await page.evaluate(() => Object.defineProperty(navigator,'geolocation',{configurable:true,value:{
      getCurrentPosition(success){success({coords:{latitude:-26.2,longitude:28.04,accuracy:10}});}
    }}));
    failTiles=true;
    await page.locator('.leaflet-control-zoom-in').click();
    await page.waitForFunction(() => document.getElementById('matching-map-status').textContent.includes('could not load'));
    await page.locator('#matching-gps').click();
    assert.equal(await page.locator('#id_latitude').inputValue(),'-26.200000');
    assert.match(await page.locator('#matching-gps-status').textContent(),/Location captured/);
    await page.setViewportSize({width:390,height:844});
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth<=innerWidth));
    assert.ok(!requested.some(url=>url.includes('tile.openstreetmap.org')));
    assert.deepEqual(errors,[]);
    console.log('PASS (offline): same Esri layer as Find SMEs; mock tiles; GPS capture; pin placement; clear coordinates; denied permission; blocked tiles preserve GPS; mobile layout; no JavaScript errors. Live imagery is not verified by this test.');
  } finally {await browser.close();}
}
main().catch(error=>{console.error(error);process.exitCode=1;});
