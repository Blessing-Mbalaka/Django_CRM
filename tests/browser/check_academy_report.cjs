const {chromium}=require(process.env.CRM_PLAYWRIGHT_MODULE || 'playwright');
const {pathToFileURL}=require('url');
const path=require('path');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CRM_BROWSER_EXECUTABLE || 'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 try {
  const page=await browser.newPage({viewport:{width:1440,height:1000}});
  await page.goto(pathToFileURL(path.resolve('docs/uat/academy-system-2026-11-17/system-report.html')).href);
  await page.locator('img').evaluateAll(images=>images.forEach(image=>image.loading='eager'));
  await page.waitForFunction(()=>[...document.images].length===13 && [...document.images].every(image=>image.complete && image.naturalWidth>0));
  await page.screenshot({path:'docs/uat/academy-system-2026-11-17/report-preview.jpg',type:'jpeg',quality:75});
  await page.setViewportSize({width:390,height:844});
  const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>window.innerWidth);
  if(overflow) throw new Error('Report overflows at mobile width');
  console.log('PASS report: 13 embedded screenshots load; desktop and mobile layout verified.');
 } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
