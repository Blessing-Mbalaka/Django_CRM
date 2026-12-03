/* Runs against the local acceptance dataset; never sends mail or touches production. */
const fs = require('fs');
const path = require('path');
const {chromium} = require(process.env.CRM_PLAYWRIGHT_MODULE || 'playwright');
const base = process.env.CRM_TEST_BASE_URL || 'http://127.0.0.1:5051';
const root = path.resolve('docs/uat/academy-system-2026-11-17');
const screenshots = path.join(root, 'screenshots');
fs.mkdirSync(screenshots, {recursive:true});
const credentials = JSON.parse(fs.readFileSync('.academy-uat-credentials.json','utf8'));
const results = {base, timestamp:new Date().toISOString(), workflows:[], screenshots:[], errors:[], consoleErrors:[], resourceWarnings:[], applicationPages:[]};
const assert = (value, message) => { if (!value) throw new Error(message); };
let browser;
async function shot(page, name) {
  await page.evaluate(() => window.scrollTo(0,0));
  await page.screenshot({path:path.join(screenshots, name+'.jpg'), type:'jpeg', quality:65, fullPage:true});
  results.screenshots.push(name+'.jpg');
}
async function login(company, username, mobile=false) {
  const context = await browser.newContext({viewport:mobile ? {width:390,height:844} : {width:1440,height:1000}});
  const page = await context.newPage();
  page.on('pageerror', error => results.errors.push(String(error)));
  page.on('console', message => { if(message.type()==='error') results.consoleErrors.push(message.text()); });
  page.on('response', response => { if(response.status()>=400 && response.status()<500) results.resourceWarnings.push(response.status()+' '+response.url()); if(response.status()>=500) results.errors.push(response.status()+' '+response.url()); });
  await page.goto(base+'/accounts/login/', {waitUntil:'domcontentloaded'});
  if (company==='uat-alpha' && username==='owner' && !mobile) await shot(page,'01-green-login');
  await page.locator('#id_company').fill(company);
  await page.locator('#id_username').fill(username);
  await page.locator('#id_password').fill(credentials.password);
  await page.getByRole('button',{name:'Sign In',exact:true}).click();
  await page.waitForURL(base+'/academy/');
  await page.waitForFunction(() => window.Academy?.events?.some(e=>e.id==='uat-growth-workshop'));
  return {context,page};
}
async function route(page, name) {
  await page.goto(base+'/academy/#'+name, {waitUntil:'domcontentloaded'});
  if (name === 'manage') await page.locator('#academyManageList').waitFor();
  else await page.waitForFunction(name=>window.Academy?.state?.page===name && window.Academy?.events?.length, name);
}
async function reload(page) {
  await page.reload({waitUntil:'domcontentloaded'});
  await page.waitForFunction(()=>window.Academy?.events?.some(e=>e.id==='uat-growth-workshop'));
}
async function api(page,url, data) {
  return page.evaluate(async ({url,data})=>{
    const token=document.cookie.split('; ').find(x=>x.startsWith('csrftoken='))?.split('=')[1];
    const response=await fetch(url,{method:data===undefined?'GET':'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-CSRFToken':decodeURIComponent(token||'')},body:data===undefined?undefined:JSON.stringify(data)});
    return {status:response.status, text:await response.text()};
  },{url,data});
}
async function run() {
  browser = await chromium.launch({executablePath:process.env.CRM_BROWSER_EXECUTABLE || 'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true,args:['--disable-gpu','--disk-cache-size=1','--disable-application-cache']});
  const alpha = await login('uat-alpha','owner');
  await shot(alpha.page,'02-alpha-dashboard');
  await route(alpha.page,'events');
  let eventCard = alpha.page.locator('.knowledge-card').filter({has:alpha.page.getByRole('heading',{name:'UAT Growth Workshop',exact:true})});
  // Restore a repeatable initial registration state through the real cancellation action.
  await api(alpha.page,'/api/v1/academy/events/uat-growth-workshop/unregister/',{});
  await reload(alpha.page);
  eventCard = alpha.page.locator('.knowledge-card').filter({has:alpha.page.getByRole('heading',{name:'UAT Growth Workshop',exact:true})});
  await eventCard.getByRole('button',{name:'Register',exact:true}).click();
  await alpha.page.getByRole('button',{name:'Confirm registration',exact:true}).click();
  await alpha.page.locator('#modal').waitFor({state:'hidden'});
  await reload(alpha.page);
  await eventCard.getByText('Registered ✓',{exact:true}).waitFor();
  await shot(alpha.page,'03-event-registration-after-refresh');
  results.workflows.push({name:'Event registration survives refresh',status:'PASS'});
  const stamp=Date.now();
  const title='UAT saved discussion '+stamp;
  await route(alpha.page,'community');
  await alpha.page.getByRole('button',{name:'Ask a Question',exact:true}).click();
  await alpha.page.locator('form[data-form="post"] [name="title"]').fill(title);
  await alpha.page.locator('form[data-form="post"] [name="body"]').fill('Alpha company discussion saved through the browser.');
  await alpha.page.locator('form[data-form="post"] [name="category"]').selectOption({label:'UAT Operations'});
  await alpha.page.getByRole('button',{name:'Publish discussion',exact:true}).click();
  await alpha.page.locator('#modal').waitFor({state:'hidden'});
  await reload(alpha.page);
  await alpha.page.getByRole('heading',{name:title,exact:true}).waitFor();
  const colleague=await login('uat-alpha','colleague');
  await route(colleague.page,'community');
  let discussion=colleague.page.locator('.discussion').filter({has:colleague.page.getByRole('heading',{name:title,exact:true})});
  await discussion.locator('summary').click();
  await discussion.locator('[name="reply"]').fill('Colleague reply persisted across refresh.');
  await discussion.getByRole('button',{name:'Add Reply',exact:true}).click();
  await colleague.page.getByText('Reply saved.',{exact:true}).waitFor();
  await reload(colleague.page);
  await discussion.locator('summary').click();
  await discussion.getByText(/Colleague reply persisted/).waitFor();
  await shot(colleague.page,'04-community-post-and-colleague-reply');
  results.workflows.push({name:'Company discussion and colleague reply survive refresh',status:'PASS'});
  const bravo=await login('uat-bravo','owner');
  await route(bravo.page,'community');
  assert(await bravo.page.getByRole('heading',{name:title,exact:true}).count()===0,'Bravo sees Alpha discussion');
  const forged=await api(bravo.page,'/api/v1/academy/forum/posts/?company=uat-alpha');
  assert(!forged.text.includes(title),'Company query parameter bypassed isolation');
  await shot(bravo.page,'05-bravo-company-isolation');
  results.workflows.push({name:'Bravo cannot see Alpha discussions even with forged company code',status:'PASS'});
  const mentor=await login('uat-mentors','mentor');
  const topic='UAT browser booking '+stamp;
  const date=new Date(Date.now()+30*86400000); date.setUTCDate(date.getUTCDate()+stamp%20);
  const bookingDate=date.toISOString().slice(0,10);
  await mentor.page.goto(base+'/academy/mentor-calendar/?date='+bookingDate);
  await mentor.page.locator('#availabilityForm [name=date]').fill(bookingDate);
  await mentor.page.locator('#availabilityForm [name=time]').fill('10:00');
  await mentor.page.locator('#availabilityForm [name=duration]').selectOption('60');
  await mentor.page.getByRole('button',{name:'Publish slot',exact:true}).click();
  await route(alpha.page,'mentorship');
  const mentorCard=alpha.page.locator('.knowledge-card').filter({has:alpha.page.getByRole('heading',{name:'Naledi Mentor',exact:true})});
  await mentorCard.getByRole('button',{name:'View available slots',exact:true}).click();
  await alpha.page.locator('form[data-form="booking"]').waitFor();
  await alpha.page.locator('form[data-form="booking"] [name="date"]').fill(bookingDate);
  await alpha.page.locator('form[data-form="booking"] [name="date"]').dispatchEvent('change');
  await alpha.page.locator('form[data-form="booking"] [name="topic"]').fill(topic);
  await alpha.page.getByRole('button',{name:'Request session',exact:true}).click();
  await alpha.page.locator('#modal').waitFor({state:'hidden'});
  await reload(alpha.page);
  await alpha.page.getByText(topic,{exact:true}).waitFor();
  await shot(alpha.page,'06-learner-booking-after-refresh');
  await route(mentor.page,'mentorship');
  const booking=mentor.page.locator('.session-row').filter({hasText:topic});
  await booking.getByRole('button',{name:'Accept',exact:true}).click();
  await mentor.page.getByText('Booking updated.',{exact:true}).waitFor();
  await reload(mentor.page);
  await booking.getByText('accepted',{exact:true}).waitFor();
  await shot(mentor.page,'07-mentor-cross-business-acceptance');
  await reload(alpha.page);
  const activeBookingId=await alpha.page.locator('.session-row').filter({hasText:topic}).locator('[data-action="booking-cancel"]').getAttribute('data-id');
  const conversationId=await alpha.page.evaluate(id=>window.Academy.conversations.find(c=>String(c.booking)===id).id,activeBookingId);
  const messageForm=alpha.page.locator(`form[data-form="message"][data-id="${conversationId}"]`);
  await messageForm.locator('[name="body"]').fill('Private message from Alpha learner '+stamp);
  await messageForm.getByRole('button',{name:'Send message',exact:true}).click();
  await alpha.page.getByText('Message saved.',{exact:true}).waitFor();
  await reload(mentor.page);
  await mentor.page.getByText(new RegExp('Private message from Alpha learner '+stamp)).waitFor();
  await shot(mentor.page,'08-private-mentor-conversation');
  const bravoBookings=await api(bravo.page,'/api/v1/academy/mentorship-bookings/?company=uat-alpha');
  assert(!bravoBookings.text.includes(topic),'Bravo sees private Alpha booking');
  results.workflows.push({name:'Booking, mentor acceptance and private message work across assigned businesses',status:'PASS'});
  await alpha.page.locator('.session-row').filter({hasText:topic}).getByRole('button',{name:'Cancel booking',exact:true}).click();
  await alpha.page.getByText('Booking updated.',{exact:true}).waitFor();
  await reload(alpha.page);
  await alpha.page.locator('.session-row').filter({hasText:topic}).getByText('cancelled',{exact:true}).waitFor();
  await shot(alpha.page,'09-booking-cancelled');
  await route(alpha.page,'events');
  await alpha.page.locator('.knowledge-card').filter({hasText:'UAT Growth Workshop'}).getByRole('button',{name:'Cancel registration',exact:true}).click();
  await alpha.page.getByText('Registration cancelled.',{exact:true}).waitFor();
  await reload(alpha.page);
  await alpha.page.locator('.knowledge-card').filter({hasText:'UAT Growth Workshop'}).getByRole('button',{name:'Register',exact:true}).waitFor();
  results.workflows.push({name:'Booking and event cancellation persist',status:'PASS'});
  const tools=await alpha.page.evaluate(()=>window.ACADEMY_TOOLS);
  for(const tool of tools.filter(t=>t.url&&!t.coming_soon)) {
    const response=await alpha.page.goto(new URL(tool.url,base).href,{waitUntil:'domcontentloaded'});
    assert(response.status()<400,tool.label+' returned '+response.status());
    results.applicationPages.push({name:tool.label,url:tool.url,status:response.status()});
  }
  await shot(alpha.page,'10-business-application-page');
  const mobile=await login('uat-alpha','owner',true);
  await route(mobile.page,'community');
  await shot(mobile.page,'11-mobile-community');
  results.workflows.push({name:'Primary business application pages load and mobile community renders',status:'PASS'});
  const reviewer=await login('original','uat.reviewer');
  await route(reviewer.page,'manage');
  await reviewer.page.locator('[data-manage-entity="mentors"]').click();
  await reviewer.page.getByRole('heading',{name:'Mentor applications',exact:true}).waitFor();
  assert(!await reviewer.page.locator('[data-manage-add]').isVisible(),'Mentor Add must be hidden');
  assert(!await reviewer.page.locator('[data-funding-import]').isVisible(),'Funding import must be hidden for mentors');
  await shot(reviewer.page,'12-platform-mentor-management');
  await reviewer.page.goto(base+'/accounts/platform-users/',{waitUntil:'domcontentloaded'});
  await reviewer.page.getByRole('heading',{name:'Platform accounts',exact:true}).waitFor();
  await shot(reviewer.page,'13-platform-account-controls');
  results.workflows.push({name:'Platform mentor review and cross-business account controls render',status:'PASS'});
  assert(results.errors.length===0,'Browser/server errors: '+results.errors.join('; '));
}
run().then(()=>{results.status='PASS';}).catch(error=>{results.status='FAIL';results.failure=String(error.stack||error);process.exitCode=1;}).finally(async()=>{
  fs.writeFileSync(path.join(root,'browser-results.json'),JSON.stringify(results,null,2));
  console.log(JSON.stringify(results,null,2));
  if(browser) await Promise.race([browser.close(),new Promise(resolve=>setTimeout(resolve,5000))]);
});
