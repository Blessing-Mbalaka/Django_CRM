const {chromium}=require(process.env.CRM_PLAYWRIGHT_MODULE || 'playwright');
const fs=require('fs'),path=require('path');
const {pathToFileURL}=require('url');
const base=process.env.CRM_TEST_BASE_URL || 'http://127.0.0.1:5051';
const credentials=JSON.parse(fs.readFileSync('.academy-uat-credentials.json','utf8'));
const out=path.resolve('docs/uat/company-administration-2026-11-17');
fs.mkdirSync(out,{recursive:true});
const result={status:'RUNNING',checks:[],screenshots:[],errors:[]};
let browser,reviewer,companyWasDisabled=false;
const assert=(v,m)=>{if(!v)throw new Error(m);};
async function login(company,username){
 const context=await browser.newContext({viewport:{width:1440,height:1000}});
 const page=await context.newPage();
 page.on('pageerror',error=>result.errors.push(String(error)));
 page.on('response',response=>{if(response.status()>=500)result.errors.push(response.status()+' '+response.url());});
 await page.goto(base+'/accounts/login/');
 await page.locator('#id_company').fill(company);
 await page.locator('#id_username').fill(username);
 await page.locator('#id_password').fill(credentials.password);
 await page.getByRole('button',{name:'Sign In',exact:true}).click();
 await page.waitForURL(base+'/academy/');
 return page;
}
async function screenshot(page,name){
 await page.evaluate(()=>window.scrollTo(0,0));
 await page.screenshot({path:path.join(out,name+'.jpg'),type:'jpeg',quality:70,fullPage:true});
 result.screenshots.push(name+'.jpg');
}
(async()=>{
 browser=await chromium.launch({executablePath:process.env.CRM_BROWSER_EXECUTABLE || 'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 try{
  reviewer=await login('original','uat.reviewer');
  const bravo=await login('uat-bravo','owner');
  const alpha=await login('uat-alpha','owner');
  await reviewer.goto(base+'/accounts/platform-companies/');
  await reviewer.getByRole('heading',{name:'Companies and integrations',exact:true}).waitFor();
  await screenshot(reviewer,'01-platform-company-overview');
  const row=reviewer.locator('tbody tr').filter({hasText:'uat-bravo'});
  await row.getByRole('button',{name:'Deactivate company',exact:true}).click();
  companyWasDisabled=true;
  await bravo.goto(base+'/academy/');
  await bravo.waitForURL(base+'/accounts/company-deactivated/');
  await bravo.getByRole('heading',{name:'Your company has been deactivated',exact:true}).waitFor();
  await screenshot(bravo,'02-company-deactivated');
  assert((await alpha.goto(base+'/academy/')).status()===200,'Alpha should stay active');
  await reviewer.locator('tbody tr').filter({hasText:'uat-bravo'}).getByRole('button',{name:'Activate company',exact:true}).click();
  companyWasDisabled=false;
  await bravo.goto(base+'/academy/');
  assert(bravo.url().includes('/accounts/login/'),'Old Bravo session must not revive');
  await bravo.locator('#id_company').fill('uat-bravo');
  await bravo.locator('#id_username').fill('owner');
  await bravo.locator('#id_password').fill(credentials.password);
  await bravo.getByRole('button',{name:'Sign In',exact:true}).click();
  await bravo.waitForURL(base+'/academy/');
  result.checks.push('Company deactivation redirects, isolates the affected company and requires fresh login after reactivation.');
  const hidden=await alpha.goto(base+'/accounts/integrations/');
  assert(hidden.status()===404,'Company API page should remain hidden while its flag is off');
  await alpha.goto(base+'/growth/');
  await alpha.waitForFunction(()=>document.querySelector('#providerStatus')?.textContent.includes('System email'));
  assert(await alpha.getByText('Get API key',{exact:true}).count()===0,'Old provider setup links must be hidden');
  await screenshot(alpha,'03-marketing-without-api-setup');
  result.checks.push('Company API management is hidden by default; legacy Get API key links are absent.');
  const email=await browser.newPage({viewport:{width:1000,height:800}});
  await email.goto(pathToFileURL(path.resolve('docs/uat/smtp-company-email-preview.html')).href);
  await email.getByRole('heading',{name:'UAT Alpha Bakery',exact:true}).waitFor();
  await screenshot(email,'04-company-branded-email-preview');
  result.checks.push('Offline system email HTML shows the company name; no live mail was sent.');
  assert(result.errors.length===0,result.errors.join('; '));
  result.status='PASS';
 }catch(error){result.status='FAIL';result.failure=String(error.stack||error);process.exitCode=1;}
 finally{
  if(companyWasDisabled && reviewer){
   try{await reviewer.goto(base+'/accounts/platform-companies/');await reviewer.locator('tbody tr').filter({hasText:'uat-bravo'}).getByRole('button',{name:'Activate company',exact:true}).click();}catch(error){result.cleanupError=String(error);}
  }
  fs.writeFileSync(path.join(out,'browser-results.json'),JSON.stringify(result,null,2));
  console.log(JSON.stringify(result,null,2));
  if(browser)await browser.close();
 }
})();
