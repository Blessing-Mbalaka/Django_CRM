import hashlib
import requests
from requests.auth import HTTPBasicAuth
from django.core.cache import cache
from apps.companies.integrations import integration_value
from apps.companies.tenancy import current_company_id


def setting(name,default=None):
    return integration_value(name,'sme_finder') or default


def token():
    fixed=setting('AFRIGIS_ACCESS_TOKEN')
    if fixed:
        return fixed
    client_id,secret=setting('AFRIGIS_CLIENT_ID'),setting('AFRIGIS_CLIENT_SECRET')
    if not client_id or not secret:
        raise ValueError('Configure AfriGIS credentials in Company integrations to use live company lookup.')
    digest=hashlib.sha256((client_id+'\0'+secret).encode()).hexdigest()
    key=f'find-smes-token:{current_company_id()}:{digest}'
    cached=cache.get(key)
    if cached:
        return cached
    response=requests.post('https://auth.afrigis.services/oauth2/token',data={'grant_type':'client_credentials','scope':'business/company-read'},auth=HTTPBasicAuth(client_id,secret),timeout=20)
    response.raise_for_status();payload=response.json()
    access=payload['access_token']
    cache.set(key,access,timeout=max(1,int(payload.get('expires_in',3600))-90))
    return access
