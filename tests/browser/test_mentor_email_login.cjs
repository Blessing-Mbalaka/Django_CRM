const {chromium}=require('playwright');
const {execFileSync}=require('child_process');
const fs=require('fs'),path=require('path');
const base='http://127.0.0.1:5052',out=path.resolve('docs/uat/mentor-email-login-2026-11-17');
const email='browser.mentor.'+Date.now()+'@example.test',password='Mentor-Browser-947!';
const results=[];
function assert(ok,msg){if(!ok)throw Error(msg)}
function record(detail){results.push({status:'PASS',detail});console.log('PASS '+detail)}
function tokenFor(){
 const code=`import os,re;os.environ.setdefault('DJANGO_SETTINGS_MODULE','jbs_crm.settings.development');from django.conf import settings;settings.DATABASES['default']['NAME']=os.path.abspath('.company-backups/system-uat/system.sqlite3');import django;django.setup();from apps.companies.models import EmailNotification;n=EmailNotification.all_companies.filter(recipient='${email}',kind='email_verification').latest('pk');print(re.search(r'/accounts/verify-email/([^/]+)/',n.text_body).group(1))`;
 return execFileSync(path.resolve('.demo-venv/Scripts/python.exe'),['-c',code],{encoding:'utf8'}).trim();
}
(async()=>{const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});try{
 const page=await browser.newPage({viewport:{width:1365,height:1000}});
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.goto(base+'/accounts/login/');await page.getByRole('link',{name:'Mentor sign in',exact:true}).click();
 assert(await page.locator('[name=company]').count()===0,'No mentor login company field');
 await page.screenshot({path:path.join(out,'01-mentor-sign-in.png'),fullPage:true});record('Business sign-in links to email-only mentor sign-in.');
 await page.getByRole('link',{name:'Apply as a mentor'}).click();
 assert(await page.locator('[name=company_code],[name=username]').count()===0,'No code or username during signup');
 await page.locator('[name=first_name]').fill('Nandi');await page.locator('[name=last_name]').fill('UAT Mentor');
 await page.locator('[name=email]').fill(email);await page.locator('[name=password1]').fill(password);await page.locator('[name=password2]').fill(password);
 await page.locator('[name=expertise]').fill('Finance and business strategy');await page.locator('[name=industries]').fill('Retail, consulting');await page.locator('[name=biography]').fill('Synthetic local test mentor; no external email.');
 await page.screenshot({path:path.join(out,'02-mentor-registration.png'),fullPage:true});
 await page.getByRole('button',{name:'Submit application'}).click();await page.waitForURL('**/mentors/verification-required/');
 record('Mentor registration saves a private pending application without asking for company code or username.');
 await page.getByRole('link',{name:'Back to sign in'}).click();await page.locator('[name=username]').fill(email);await page.locator('[name=password]').fill(password);await page.getByRole('button',{name:'Sign In',exact:true}).click();await page.waitForURL('**/mentors/verification-required/');
 await page.locator('summary').click();assert(await page.locator('[name=company]').count()===0,'Email-only resend');
 await page.screenshot({path:path.join(out,'03-unverified-login-blocked.png'),fullPage:true});record('Unverified sign-in is blocked; resend asks only for email.');
 const response=await page.goto(base+'/academy/');assert(page.url().includes('/accounts/login/'),'No unverified app access');
 await page.goto(base+'/accounts/verify-email/'+tokenFor()+'/');await page.getByRole('button',{name:'Verify my email'}).click();
 assert((await page.locator('body').innerText()).includes('email and password'),'Correct verification instructions');await page.screenshot({path:path.join(out,'04-email-verified.png'),fullPage:true});
 await page.getByRole('link',{name:'Sign in',exact:true}).click();await page.locator('[name=username]').fill(email);await page.locator('[name=password]').fill(password);await page.getByRole('button',{name:'Sign In',exact:true}).click();await page.waitForURL('**/academy/');
 await page.screenshot({path:path.join(out,'05-verified-mentor-workspace.png'),fullPage:true});record('Verification link confirms email; mentor signs in using email/password and reaches academy.');
 const data=execFileSync(path.resolve('.demo-venv/Scripts/python.exe'),['-c',`import os;os.environ.setdefault('DJANGO_SETTINGS_MODULE','jbs_crm.settings.development');from django.conf import settings;settings.DATABASES['default']['NAME']=os.path.abspath('.company-backups/system-uat/system.sqlite3');import django;django.setup();from apps.academy.models import MentorProfile;p=MentorProfile.objects.get(user__email='${email}');print(p.is_approved,p.is_active)`],{encoding:'utf8'}).trim();assert(data==='False False','Still pending/invisible after verification');record('Email verification does not approve or publish the mentor.');
 const anonymous=await browser.newPage();await anonymous.goto(base+'/accounts/mentors/login/');await anonymous.getByRole('link',{name:'Forgot your password?'}).click();assert(await anonymous.locator('[name=company]').count()===0,'Email-only reset');await anonymous.screenshot({path:path.join(out,'06-mentor-password-reset.png'),fullPage:true});await anonymous.locator('[name=email]').fill(email);await anonymous.getByRole('button',{name:'Send Reset Link'}).click();await anonymous.waitForURL('**/mentors/password-reset/sent/');assert((await anonymous.locator('body').innerText()).includes('Check your inbox'),'Inbox guidance');record('Mentor password recovery accepts email alone and displays inbox guidance.');
 assert(errors.length===0,'No browser script errors');fs.writeFileSync(path.join(out,'browser-results.json'),JSON.stringify({results,errors},null,2));
 }finally{await browser.close()}})().catch(e=>{console.error(e);process.exitCode=1});
