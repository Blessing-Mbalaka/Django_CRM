from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.cache import never_cache
from .forms import IntegrationForm
from .integrations import PROVIDERS, decrypt_values, encrypt_values, integration_summary, require_platform_admin
from .models import Company, CompanyIntegration
from .tenancy import require_company_admin


@login_required
@sensitive_post_parameters()
def company_integrations(request, provider='twilio_sms'):
    require_company_admin(request.user)
    if not settings.COMPANY_INTEGRATIONS_UI_ENABLED or provider not in PROVIDERS:
        raise Http404
    record = CompanyIntegration.objects.filter(provider=provider).first()
    form = IntegrationForm(request.POST if request.method == 'POST' else None,provider=provider,initial={'enabled':record.is_enabled if record else True})
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                # Serialize first-create/updates for one company without a global lock.
                Company.objects.select_for_update().get(pk=request.company.pk)
                record = CompanyIntegration.objects.filter(provider=provider).first() or CompanyIntegration(company=request.company,provider=provider)
                values = {} if form.cleaned_data['clear_credentials'] else decrypt_values(record)
                if not form.cleaned_data['clear_credentials']:
                    values.update({key:form.cleaned_data[key] for key in PROVIDERS[provider][1] if form.cleaned_data.get(key)})
                record.encrypted_settings = encrypt_values(request.company.pk,provider,values) if values else ''
                record.is_enabled = form.cleaned_data['enabled']
                record.save()
        except ImproperlyConfigured as exc:
            form.add_error(None,str(exc))
        else:
            messages.success(request,'Integration settings saved securely.')
            return redirect('accounts:integration_provider',provider=provider)
    from django.urls import reverse
    from urllib.parse import urlencode
    callback = request.build_absolute_uri(reverse('marketing:twilio-status-webhook' if provider == 'twilio_sms' else 'marketing:meta-webhook')) + '?' + urlencode({'company':request.company.slug})
    return render(request,'companies/integrations.html',{'form':form,'provider':provider,'provider_label':PROVIDERS[provider][0],'providers':integration_summary(request.company),'callback_url':callback})


@login_required
def platform_companies(request):
    require_platform_admin(request.user)
    from django.core.paginator import Paginator
    page = Paginator(Company.objects.order_by('name'),25).get_page(request.GET.get('page'))
    rows = [{'company':company,'integrations':integration_summary(company)} for company in page]
    from functionalities.marketing.providers.status import provider_status
    return render(request,'companies/platform_companies.html',{'rows':rows,'page':page,'email_status':provider_status()['smtp_email']})


@login_required
@require_POST
def company_status(request, pk):
    require_platform_admin(request.user)
    with transaction.atomic():
        company = get_object_or_404(Company.objects.select_for_update(),pk=pk)
        if company.is_original or company.pk == request.user.company_id:
            messages.error(request,'The platform workspace and your own company cannot be deactivated here.')
        elif request.POST.get('action') in ('activate','deactivate'):
            company.is_active = request.POST['action'] == 'activate'
            company.save(update_fields=['is_active'])
            messages.success(request,f'{company.name} has been '+('activated.' if company.is_active else 'deactivated.'))
    return redirect('accounts:platform_companies')


@never_cache
def company_deactivated(request):
    if request.user.is_authenticated:
        if request.user.company.is_active:
            return redirect('academy:index')
        name = request.user.company.name
        logout(request)
        request.session['deactivated_company_name'] = name
    list(messages.get_messages(request))  # Do not show an old welcome toast on an access-denied page.
    return render(request,'companies/deactivated.html',{'company_name':request.session.get('deactivated_company_name','Your company')})
