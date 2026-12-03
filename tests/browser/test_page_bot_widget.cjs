/* Offline UI acceptance using the real templates/scripts and intercepted APIs.
   Backend integration is covered by apps.ai.test_page_bots.
   Run: node tests/browser/test_page_bot_widget.cjs */
const {chromium} = require('../../.demo-venv/Lib/site-packages/playwright/driver/package');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
let chats = [], messages = [], saved = [];
const pages = ['general', 'accounting', 'funding', 'tasks'];
const capabilities = ['profile', 'knowledge', 'financial', 'operations', 'funding', 'products'];
const read = file => fs.readFileSync(path.join(root, file), 'utf8');
function template(file) {
  return read(file).replace(/\{% csrf_token %\}/g, '<input name="csrfmiddlewaretoken" type="hidden" value="synthetic-token">')
    .replace(/\{% static '([^']+)' %\}/g, '/static/$1')
    .replace(/\{% url 'ai:studio-section' section='([^']+)' %\}/g, '/ai/studio/$1/')
    .replace(/\{%[^%]*%\}/g, '');
}
function html(editor) {
  const widget = template('templates/ai/_page_bot.html');
  let content = '<main><h1>Business workspace</h1></main>';
  if(editor) {
    const raw = read('templates/ai/page_bots.html');
    content = raw.split('{% block content %}')[1].split('{% endblock %}')[0]
      .replace(/\{% static '([^']+)' %\}/g, '/static/$1')
      .replace(/\{% csrf_token %\}/g, '<input name="csrfmiddlewaretoken" type="hidden" value="test">')
      .replace(/\{%[^%]*%\}/g, '/');
    content += '<script defer src="/static/sme/ai/page-bot-editor.js"></script>';
  }
  return '<!doctype html><html><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head><body>' + content + widget + '</body></html>';
}
(async () => {
  let browser, page;
  const errors = [];
  try {
    browser = await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe', headless:true});
    const context = await browser.newContext({viewport:{width:1440,height:1000}});
    page = await context.newPage();
    page.on('pageerror', error => errors.push(error.message));
    page.on('console', message => {if(message.type() === 'error') console.error(message.text());});
    await context.route('**/*', async route => {
      const request = route.request(), url = new URL(request.url());
      if(url.pathname.startsWith('/static/')) {
        const relative = url.pathname.slice(1);
        return route.fulfill({body:fs.readFileSync(path.join(root, relative)), contentType:relative.endsWith('.js') ? 'application/javascript' : relative.endsWith('.css') ? 'text/css' : 'image/svg+xml'});
      }
      const prefix = '/api/v1/ai/studio/page-bots/';
      if(!url.pathname.startsWith(prefix)) return route.fulfill({body:html(url.pathname.includes('page-bots')),contentType:'text/html'});
      const endpoint = url.pathname.slice(prefix.length);
      const target = url.searchParams.get('path') || '/accounting/';
      const workspace = target.includes('funding') ? 'funding' : target.includes('accounting') ? 'accounting' : 'ai';
      let data;
      if(endpoint === 'context/') data = {page:workspace,name:'SME Bot',greeting:'How can I help your business?',enabled:true,is_admin:true};
      else if(endpoint === 'activity/') data = {messages};
      else if(endpoint === 'company-profile/') data = {business_description:'Solar installation',industry:'Energy',location:'Gauteng',interests:'Equipment funding'};
      else if(endpoint === 'configuration/') {
        if(request.method() === 'PUT') saved.push(request.postDataJSON());
        data = {bots:saved,pages,capabilities,agents:[]};
      } else if(endpoint === 'conversations/' && request.method() === 'POST') {
        const input = request.postDataJSON(), id = input.conversation_id || chats.length + 1;
        if(!chats.some(c => c.id === id)) chats.push({id,page:input.path.includes('funding') ? 'funding' : 'accounting',title:input.question});
        data = {id:messages.length+1,conversation_id:id,question:input.question,page:chats.find(c=>c.id===id).page,status:'queued',result:{}};
        messages.push(data);
      } else if(endpoint === 'conversations/') data = {conversations:chats.filter(c=>c.page===workspace)};
      else if(/^conversations\/\d+\/$/.test(endpoint)) {
        const id = Number(endpoint.split('/')[1]), chat = chats.find(c=>c.id===id);
        data = {...chat,messages:messages.filter(m=>m.conversation_id===id)};
      } else throw new Error('Unexpected endpoint ' + endpoint);
      await route.fulfill({json:data,status:request.method()==='POST' ? 202 : 200});
    });
    await page.goto('http://sme.test/accounting/');
    await page.locator('#sme-bot-launch').click({timeout:30000});
    await page.locator('#sme-bot-question').fill('How are our solar finances?');
    await page.locator('#sme-bot-send').click();
    await page.waitForFunction(()=>document.querySelectorAll('.sme-bot-message.user').length===1);
    await page.goto('http://sme.test/academy/funding/');
    await page.locator('#sme-bot-badge').waitFor({state:'visible'});
    messages[0].status='completed';
    messages[0].result={answer:'Review your recorded cash position.',sources:[{id:'B:finance',title:'Financial records',text:'Cash: ZAR 10000'}],follow_ups:['What should we do next?']};
    await page.goto('http://sme.test/accounting/');
    await page.getByText('Review your recorded cash position.', {exact:true}).waitFor();
    await page.getByRole('button',{name:'What should we do next?',exact:true}).click();
    assert.equal(await page.locator('#sme-bot-question').inputValue(),'What should we do next?');
    await page.locator('#sme-bot-send').click();
    await page.waitForFunction(()=>document.querySelectorAll('.sme-bot-message.user').length===2);
    assert.equal(messages[0].conversation_id,messages[1].conversation_id);
    await page.locator('#sme-bot-new').click();
    assert.equal(await page.locator('.sme-bot-message.user').count(),0);
    await page.locator('#sme-bot-history').selectOption('1');
    await page.waitForFunction(()=>document.querySelectorAll('.sme-bot-message.user').length===2);
    await page.setViewportSize({width:390,height:844});
    const box = await page.locator('#sme-bot-panel').boundingBox();
    assert(box.x>=0 && box.x+box.width<=390 && box.y>=0 && box.y+box.height<=844);
    await page.screenshot({path:path.join(os.tmpdir(),'sme-page-bot-mobile.png')});
    await page.goto('http://sme.test/ai/studio/page-bots/');
    await page.waitForFunction(()=>document.querySelector('#pb-page').options.length===4);
    await page.locator('#pb-page').selectOption('accounting');
    await page.locator('#pb-name').fill('Accounting companion');
    await page.getByRole('button',{name:'Save assistant',exact:true}).click();
    await page.getByText('Assistant saved. Reload a workspace to use its updated settings.',{exact:true}).waitFor();
    assert.equal(saved[0].name,'Accounting companion');
    assert.deepEqual(errors,[]);
    console.log('PASS: Desktop/mobile widget, cross-page background restore, follow-ups, new chat, history and admin save. No browser script errors.');
  } catch(error) {console.error(error); console.error('Browser errors:',errors); if(page) console.error(await page.locator('#sme-page-bot').evaluate(n=>({hidden:n.hidden,text:n.innerText.slice(0,500),csrf:!!n.querySelector('[name=csrfmiddlewaretoken]')}))); process.exitCode=1;}
  finally {if(browser) await browser.close();}
})();
