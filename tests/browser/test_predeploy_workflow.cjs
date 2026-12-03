// Run scripts/run_predeploy_uat.py first. Uses synthetic accounts and captured mail only.
const {chromium} = require('../../.demo-venv/Lib/site-packages/playwright/driver/package');
const {execFileSync} = require('node:child_process');
const fs = require('node:fs'), path = require('node:path'), assert = require('node:assert/strict');
const root = path.resolve(__dirname,'../..'), base = 'http://127.0.0.1:5067';
const area = path.join(root,'.company-backups/predeploy-uat');
const fixture = JSON.parse(fs.readFileSync(path.join(area,'fixtures.json'),'utf8'));
const stamp = Date.now(), email = `mentor.${stamp}@example.test`, name = `Workflow Mentor ${stamp}`;
const password = 'Workflow-Mentor-947!';
const errors = [];
function inspect() {
  const code = `import os,json,re;from pathlib import Path;os.environ['DJANGO_SETTINGS_MODULE']='jbs_crm.settings.development';from django.conf import settings;settings.DATABASES['default']['NAME']=Path('.company-backups/predeploy-uat/uat.sqlite3').resolve();import django;django.setup();from apps.academy.models import MentorInvitation,MentorProfile;from apps.companies.models import EmailNotification;from django.urls import reverse;email=${JSON.stringify(email)};i=MentorInvitation.objects.get(email=email);p=MentorProfile.objects.filter(user__email=email).first();n=EmailNotification.all_companies.filter(recipient=email,kind='email_verification').order_by('-pk').first();print(json.dumps({'invitation_url':reverse('accounts:mentor_invitation_response',args=[i.token]),'mentor_id':p.pk if p else None,'verification_url':re.search(r'https?://[^\\s]+/accounts/verify-email/[^\\s]+',n.text_body).group(0) if n else None,'invitation_count':MentorInvitation.objects.filter(email=email).count()}))`;
  return JSON.parse(execFileSync(path.join(root,'.demo-venv/Scripts/python.exe'),['-c',code],{cwd:root,encoding:'utf8'}));
}
async function api(page,url,method='GET',data) {
  return page.evaluate(async ({url,method,data})=>{
    const csrf=document.cookie.split('; ').find(value=>value.startsWith('csrftoken='))?.slice(10);
    const response=await fetch(url,{method,credentials:'same-origin',headers:{'Content-Type':'application/json','X-CSRFToken':csrf || ''},...(data?{body:JSON.stringify(data)}:{})});
    return {status:response.status,data:await response.json()};
  },{url,method,data});
}
(async()=>{
  const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe'});
  try {
    async function pageFor(role) {
      const context=await browser.newContext({viewport:{width:1440,height:1000}});
      await context.route('**/*',route=>new URL(route.request().url()).origin===base ? route.continue() : route.abort());
      if(role)await context.addCookies([{name:'sessionid',value:fixture[role].session,url:base}]);
      const page=await context.newPage(); page.on('pageerror',e=>errors.push(String(e)));
      return page;
    }
    const admin=await pageFor('platform'), owner=await pageFor('owner'), staff=await pageFor('staff');
    await admin.goto(base+'/academy/');
    await admin.locator('[data-route=manage]').click();
    await admin.locator('[data-manage-entity=mentors]').click();
    await admin.locator('[data-mentor-invite]').click();
    const invite=admin.locator('#academyManageForm');
    await invite.locator('[name=name]').fill(name); await invite.locator('[name=email]').fill(email);
    await invite.locator('[name=biography]').fill('Practical business support and cash-flow mentoring.');
    await invite.locator('[name=technical_expertise]').fill('Cash flow');
    await admin.locator('#academyManageSave').click();
    await admin.locator('#mentorOnboarding').getByText(email,{exact:false}).waitFor();
    assert.equal((await api(admin,'/api/v1/academy/manage/mentors/invite/','POST',{name,email})).status,400);
    assert.equal(inspect().invitation_count,1);
    console.log('PASS: Administration invites a mentor once; duplicate requests create no duplicate invitation.');
    const mentor=await pageFor();
    await mentor.goto(base+inspect().invitation_url);
    await mentor.locator('button[name=decision][value=accept]').click();
    await mentor.waitForURL('**/accounts/mentors/register/');
    await mentor.locator('[name=first_name]').fill('Workflow');
    await mentor.locator('[name=last_name]').fill('Mentor '+stamp);
    await mentor.locator('[name=expertise]').fill('Cash flow');
    await mentor.locator('[name=biography]').fill('Practical business mentoring.');
    await mentor.locator('[name=password1]').fill(password); await mentor.locator('[name=password2]').fill(password);
    await mentor.locator('form').filter({has:mentor.locator('[name=password1]')}).locator('button[type=submit]').click();
    await mentor.waitForURL('**/accounts/mentors/verification-required/');
    const details=inspect(); assert(details.verification_url);
    await mentor.goto(details.verification_url); await mentor.getByRole('button',{name:'Verify my email'}).click();
    await mentor.goto(base+'/accounts/mentors/login/');
    await mentor.locator('[name=username]').fill(email); await mentor.locator('[name=password]').fill(password);
    await mentor.getByRole('button',{name:'Sign In',exact:true}).click(); await mentor.waitForURL('**/academy/');
    console.log('PASS: Invitation acceptance, private password creation, email confirmation and mentor sign-in.');
    await admin.locator('[data-manage-entity=mentors]').click();
    const row=admin.locator('#academyManageList .manage-row').filter({hasText:'Workflow Mentor '+stamp});
    await row.getByRole('button',{name:'Edit',exact:true}).click();
    await invite.locator('[name=is_approved]').check(); await invite.locator('[name=is_active]').check();
    await admin.locator('#academyManageSave').click();
    await owner.goto(base+'/academy/');
    assert.equal(await owner.locator('[data-route=manage]').count(),0);
    assert.equal((await api(owner,'/api/v1/academy/manage/mentors/')).status,403);
    const directory=await api(owner,'/api/v1/academy/mentors/');
    assert((directory.data.results || directory.data).some(item=>item.id===details.mentor_id));
    console.log('PASS: Approval publishes the mentor; business owners cannot access platform administration.');
    // Publish a real availability slot through the mentor's calendar form.
    await mentor.goto(base+'/academy/mentor-calendar/');
    const calendarForms=await mentor.locator('form').evaluateAll(forms=>forms.map(form=>({action:form.action,names:[...form.elements].map(e=>e.name)})));
    fs.writeFileSync(path.join(area,'calendar-form.json'),JSON.stringify(calendarForms));
    const day=new Date(Date.now()+5*86400000).toISOString().slice(0,10);
    await mentor.locator('#availabilityForm [name=date]').fill(day);
    await mentor.locator('#availabilityForm [name=time]').fill('10:00');
    await mentor.locator('#availabilityForm [name=duration]').selectOption('60');
    await mentor.getByRole('button',{name:'Publish slot',exact:true}).click();
    const slots=await api(owner,`/api/v1/academy/mentors/${details.mentor_id}/slots/`);
    assert.equal(slots.data.slots.length,1);
    await staff.goto(base+'/academy/');
    const attempts=await Promise.all([owner,staff].map(page=>api(page,'/api/v1/academy/mentorship-bookings/','POST',{
      mentor:details.mentor_id,slot:slots.data.slots[0].id,topic:'Concurrent booking check'
    })));
    assert.deepEqual(attempts.map(result=>result.status).sort(),[201,400]);
    const winnerIndex=attempts.findIndex(result=>result.status===201), winner=[owner,staff][winnerIndex], loser=[owner,staff][1-winnerIndex];
    const booking=attempts[winnerIndex].data;
    assert.equal((await api(mentor,`/api/v1/academy/mentorship-bookings/${booking.id}/accept/`,'POST',{})).status,200);
    const chats=await api(winner,'/api/v1/academy/conversations/');
    const chat=(chats.data.results || chats.data).find(item=>item.booking===booking.id);
    assert(chat);
    assert.equal((await api(winner,'/api/v1/academy/messages/','POST',{conversation:chat.id,body:'Private test message'})).status,201);
    assert.equal((await api(mentor,'/api/v1/academy/messages/','POST',{conversation:chat.id,body:'Mentor test reply'})).status,201);
    assert.equal((await api(loser,`/api/v1/academy/conversations/${chat.id}/`)).status,404);
    assert.equal((await api(mentor,`/api/v1/academy/mentorship-bookings/${booking.id}/accept/`,'POST',{})).status,400);
    console.log('PASS: Mentor availability, two simultaneous booking attempts, one reservation, mentor acceptance and private participant-only chat.');
    await owner.goto(base+'/academy/#diagnostic');
    await owner.waitForSelector('form[data-form=diagnostic]');
    for(let index=0;index<18;index++) {
      await owner.locator('input[name=answer][value="75"]').check();
      await owner.locator('form[data-form=diagnostic] button[type=submit]').click();
    }
    await owner.getByText('Your business capability snapshot',{exact:true}).waitFor();
    const saved=await api(owner,'/api/v1/academy/diagnostics/business-baseline/');
    assert.equal(saved.data.latest.assessment_snapshot.stage,'Managing consistently');
    await staff.goto(base+'/academy/');
    assert.equal((await api(staff,'/api/v1/academy/diagnostics/business-baseline/')).data.latest,null);
    await owner.reload(); await owner.getByRole('button',{name:'View last saved assessment',exact:true}).click();
    await owner.getByText('Your business capability snapshot',{exact:true}).waitFor();
    assert.equal(await owner.locator('[data-route=growth]').count(),0);
    console.log('PASS: All 18 diagnostic questions save, survive reload and stay scoped to the submitting user and company.');
    await owner.goto(base+'/accounts/team/');
    for(const width of [1440,390]) {
      await owner.setViewportSize({width,height:1000});
      assert(await owner.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      const panel=owner.locator('.team-invite-panel'); await panel.scrollIntoViewIfNeeded();
      const box=await panel.boundingBox(); assert(box.x>=0 && box.x+box.width<=width);
      await owner.screenshot({path:path.join(area,`team-${width}.png`)});
    }
    await admin.setViewportSize({width:390,height:1000});
    await admin.waitForFunction(()=>getComputedStyle(document.getElementById('sidebar')).visibility === 'hidden');
    assert(await admin.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await admin.screenshot({path:path.join(area,'administration-mobile.png')});
    assert.deepEqual(errors,[]);
    console.log('PASS: Team-page desktop/mobile styling and Administration mobile layout; no browser script errors.');
  } finally {await browser.close();}
})().catch(error=>{console.error(error);console.error(errors);process.exitCode=1;});
