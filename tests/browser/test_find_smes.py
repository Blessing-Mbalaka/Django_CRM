"""Live browser checks using existing synthetic demo accounts, with fixture cleanup."""
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit,unquote

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
os.environ.setdefault('DJANGO_SETTINGS_MODULE','jbs_crm.settings.development')
import django
django.setup()
from django.test import Client
from apps.accounts.models import User
from apps.find_smes.models import BusinessListing
from playwright.sync_api import sync_playwright

OUT=ROOT/'docs/uat/find-smes'
OUT.mkdir(parents=True,exist_ok=True)
BASE='http://127.0.0.1:5064'
FIXTURE='Find SMEs browser test fixture'


def cookie_for(user):
    client=Client();client.force_login(user)
    return {'name':'sessionid','value':client.cookies['sessionid'].value,'url':BASE}


def main():
    alpha=User.objects.select_related('company').get(company__slug='sme-bot-alpha',username='bot.admin')
    beta=User.objects.select_related('company').get(company__slug='sme-bot-beta',username='bot.admin')
    if BusinessListing.objects.filter(company=alpha.company,entry_type='registration').exists():
        raise RuntimeError('Existing demo registration found; refusing to overwrite it.')
    cookies=[cookie_for(alpha),cookie_for(beta)]
    errors=[];results=[]
    try:
        with sync_playwright() as p:
            launch={'executable_path':'C:/Program Files/Google/Chrome/Application/chrome.exe','headless':True}
            proxy_url=os.environ.get('HTTPS_PROXY') or os.environ.get('https_proxy')
            if proxy_url:
                proxy=urlsplit(proxy_url)
                launch['proxy']={'server':f'{proxy.scheme}://{proxy.hostname}:{proxy.port}','bypass':'127.0.0.1,localhost'}
                if proxy.username:launch['proxy'].update(username=unquote(proxy.username),password=unquote(proxy.password or ''))
            browser=p.chromium.launch(**launch)
            context=browser.new_context(viewport={'width':1440,'height':1000},ignore_https_errors=True,geolocation={'latitude':-25.7479,'longitude':28.2293,'accuracy':10},permissions=['geolocation'])
            context.add_cookies([cookies[0]])
            page=context.new_page();page.on('pageerror',lambda error:errors.append(str(error)))
            page.goto(BASE+'/find-smes/')
            page.wait_for_function("document.getElementById('info').textContent.includes('Showing')",timeout=60000)
            assert page.locator('#crmSidebar').is_visible()
            assert page.locator('.leaflet-container').is_visible()
            page.wait_for_function("document.querySelectorAll('.leaflet-tile-loaded').length>0",timeout=20000)
            results.append({'check':'Live basemap tiles','result':'Esri raster tiles loaded through the configured test-network proxy.'})
            assert not page.locator('#filterBox').is_visible()
            page.locator('#btnFilter').click()
            assert page.locator('#filterBox').is_visible()
            page.locator('#btnFilter').click()
            assert page.locator('#file').count()==0
            results.append({'check':'Desktop map and business-owner import restrictions','result':page.locator('#info').inner_text()})
            page.screenshot(path=str(OUT/'desktop.png'),full_page=True)
            page.locator('#search').fill('Coffee')
            page.get_by_role('button',name='Search',exact=True).first.click()
            page.wait_for_function("document.getElementById('info').textContent.includes('matching')",timeout=30000)
            results.append({'check':'Map search','result':page.locator('#info').inner_text()})
            page.goto(BASE+'/find-smes/my-business/')
            page.wait_for_function("document.getElementById('registry-name').value.length>0")
            page.locator('#registry-name').fill(FIXTURE)
            page.locator('#registry-service').select_option('Professional & Financial Services')
            page.locator('#registry-province').select_option('Gauteng')
            page.locator('#registry-location').fill('Synthetic browser test, Pretoria city centre; not a real registered business.')
            page.get_by_role('button',name='Use my current GPS location').click()
            page.wait_for_function("document.getElementById('registry-latitude').value==='-25.74790'")
            page.get_by_role('button',name='Publish my business',exact=True).click()
            page.wait_for_function("document.getElementById('registry-message').textContent.includes('published')",timeout=15000)
            results.append({'check':'GPS business registration','result':page.locator('#registry-message').inner_text()})
            page.screenshot(path=str(OUT/'gps-registration.png'),full_page=True)
            other=browser.new_context(viewport={'width':1440,'height':1000},ignore_https_errors=True);other.add_cookies([cookies[1]])
            other_page=other.new_page();other_page.goto(BASE+'/find-smes/my-business/')
            body=other_page.evaluate("async () => (await fetch('/find-smes/api/businesses?q='+encodeURIComponent('Find SMEs browser test fixture'))).json()")
            assert body['count']==1
            own=other_page.evaluate("async () => (await fetch('/find-smes/api/my-business')).json()")
            assert not own['exists']
            results.append({'check':'Shared pool, separate entry ownership','result':'Second company can find the published entry; it does not become that company’s editable entry.'})
            page.set_viewport_size({'width':390,'height':844});page.goto(BASE+'/find-smes/')
            page.wait_for_function("document.getElementById('info').textContent.includes('Showing')",timeout=60000)
            assert page.locator('#toolsToggle').is_visible()
            assert page.locator('.leaflet-container').is_visible()
            page.screenshot(path=str(OUT/'mobile.png'),full_page=True)
            results.append({'check':'Mobile layout','result':'Map, navigation controls and collapsible data tools visible at 390 px.'})
            browser.close()
        if errors:
            raise AssertionError(errors)
        print(json.dumps({'checks':results,'page_errors':errors},indent=2))
    finally:
        # Only remove the exact fixture this script was allowed to create.
        BusinessListing.objects.filter(company=alpha.company,entry_type='registration',name=FIXTURE).delete()


if __name__=='__main__':main()
