const {chromium}=require(process.env.CRM_PLAYWRIGHT_MODULE || 'playwright');
const fs=require('fs'),path=require('path');
const credentials=JSON.parse(fs.readFileSync('.academy-uat-credentials.json','utf8'));
const base=process.env.CRM_TEST_BASE_URL || 'http://127.0.0.1:5051';
const out=path.resolve('docs/uat/scroll-layout-2026-11-17');
fs.mkdirSync(out,{recursive:true});
const assert=(value,message)=>{if(!value)throw new Error(message);};
async function check(page,selector){
 return page.locator(selector).evaluate(element=>{
  const header=document.querySelector('.topbar'), before=header?.getBoundingClientRect().top;
  element.scrollTop=element.scrollHeight;
  return {height:element.clientHeight,total:element.scrollHeight,scrolled:element.scrollTop,body:document.documentElement.scrollHeight,viewport:innerHeight,headerBefore:before,headerAfter:header?.getBoundingClientRect().top};
 });
}
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CRM_BROWSER_EXECUTABLE || 'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 const results=[];
 try{
  const page=await browser.newPage({viewport:{width:1440,height:900}});
  await page.goto(base+'/accounts/login/');
  await page.locator('#id_company').fill('original');
  await page.locator('#id_username').fill('uat.reviewer');
  await page.locator('#id_password').fill(credentials.password);
  await page.getByRole('button',{name:'Sign In',exact:true}).click();
  await page.waitForURL(base+'/academy/');
  await page.goto(base+'/academy/#courses');
  await page.waitForFunction(()=>window.Academy?.courses?.length>20 && window.Academy.state.page==='courses');
  let value=await check(page,'#academyApp');
  assert(value.height>200 && value.scrolled>0 && value.body<=value.viewport+2,'Academy content must scroll without stretching the document');
  assert(Math.abs(value.headerAfter-value.headerBefore)<1,'Academy header moved');
  results.push({page:'Academy courses',...value});
  await page.screenshot({path:path.join(out,'01-scrollable-academy.jpg'),type:'jpeg',quality:70,animations:'disabled'});
  await page.goto(base+'/academy/#manage');
  await page.locator('#academyManageList .manage-row').first().waitFor();
  value=await check(page,'#academyManageList');
  assert(value.height>200 && value.scrolled>0 && value.total>value.height,'Long management records must scroll inside their list');
  results.push({page:'Management records',...value});
  await page.screenshot({path:path.join(out,'02-scrollable-management.jpg'),type:'jpeg',quality:70,animations:'disabled'});
  await page.setViewportSize({width:390,height:844});
  await page.goto(base+'/academy/#courses');
  await page.waitForFunction(()=>window.Academy?.courses?.length>20 && window.Academy.state.page==='courses');
  value=await check(page,'#academyApp');
  assert(value.height>200 && value.scrolled>0 && value.body<=value.viewport+2,'Mobile Academy must stay within the viewport');
  results.push({page:'Mobile Academy',...value});
  await page.screenshot({path:path.join(out,'03-mobile-scroll.jpg'),type:'jpeg',quality:70,animations:'disabled'});
  await page.setViewportSize({width:1440,height:900});
  await page.goto(base+'/growth/');
  await page.waitForFunction(()=>document.querySelector('#content .panel'));
  await page.locator('#content').evaluate(element=>{const fixture=document.createElement('div');fixture.style.height='4000px';fixture.textContent='Temporary long-content layout fixture';element.append(fixture);});
  value=await check(page,'#content');
  assert(value.height>200 && value.scrolled>0 && value.body<=value.viewport+2,'Marketing content must stay within the viewport');
  results.push({page:'Marketing long-content fixture',...value});
  await page.goto(base+'/accounts/platform-users/');
  value=await check(page,'.page-content');
  assert(value.height>200 && value.scrolled>0 && value.body<=value.viewport+2,'Account lists must scroll inside the page content');
  results.push({page:'Platform account list',...value});
  await page.screenshot({path:path.join(out,'04-scrollable-account-list.jpg'),type:'jpeg',quality:70,animations:'disabled'});
  fs.writeFileSync(path.join(out,'results.json'),JSON.stringify({status:'PASS',checks:results},null,2));
  console.log(JSON.stringify({status:'PASS',checks:results},null,2));
 }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
