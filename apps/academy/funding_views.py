import csv
import io
from urllib.parse import urlencode
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from .permissions import is_academy_manager
from .models import FundingOpportunity, FundingSyncRun, FundingOpportunityView
from .funding_directory import opportunities_for_user, unseen_opportunities
from .funding_sources import SOURCES, AUDIENCES, sync_source
from .funding_import import import_funding_csv, FUNDING_CSV_HEADERS


class SourceRefreshForm(forms.Form):
    source = forms.ChoiceField(choices=[(key, item.name) for key, item in SOURCES.items()])
    page_size = forms.IntegerField(min_value=1, max_value=100, initial=10, label='Records to request')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'


@login_required
@require_http_methods(['GET', 'POST'])
def funding_directory(request):
    manager = is_academy_manager(request.user)
    refresh_form = SourceRefreshForm()
    if request.method == 'POST':
        if not manager:
            raise PermissionDenied('Only platform administrators can import public opportunities.')
        action = request.POST.get('action')
        if action == 'refresh':
            refresh_form = SourceRefreshForm(request.POST)
            if refresh_form.is_valid():
                key = refresh_form.cleaned_data['source']
                lock = f'funding-refresh:{key}'
                if not cache.add(lock, True, timeout=300):
                    messages.error(request, 'This source is already refreshing. Try again shortly.')
                else:
                    try:
                        run = sync_source(key, page_size=refresh_form.cleaned_data['page_size'])
                        level = messages.SUCCESS if run.status == 'success' else messages.WARNING
                        messages.add_message(request, level, SOURCES[key].name+': '+run.message)
                    finally:
                        cache.delete(lock)
                return redirect('academy:funding_directory')
        elif action == 'import_csv':
            upload = request.FILES.get('file')
            if not upload or upload.size > 2*1024*1024:
                messages.error(request, 'Choose a UTF-8 CSV up to 2 MB.')
            else:
                result = import_funding_csv(upload, commit=True)
                if result.is_valid:
                    messages.success(request, f'{result.imported} opportunities imported.')
                    return redirect('academy:funding_directory')
                for error in result.errors[:10]:
                    messages.error(request, f'Row {error["row"]}: {error["error"]}')
        else:
            messages.error(request, 'Choose an import action.')
    parameters = request.GET.copy()
    parameters.pop('page', None)
    view_mode = request.GET.get('view') if request.GET.get('view') in ('table', 'tiles') else 'auto'
    tile_parameters = parameters.copy()
    tile_parameters['view'] = 'tiles'
    table_parameters = parameters.copy()
    table_parameters['view'] = 'table'
    tender_parameters = table_parameters.copy()
    tender_parameters['type'] = 'tender'
    published = FundingOpportunity.objects.filter(is_published=True)
    source_cards = []
    for key, source in SOURCES.items():
        source_cards.append({'source': source, 'last_run': FundingSyncRun.objects.filter(source_key=key).order_by('-started_at').first(), 'count': published.filter(source_key=key).count()})
    icon = 'M3 8l9-5 9 5H3zM5 10v8M12 10v8M19 10v8M3 21h18'
    return render(request, 'academy/funding_directory.html', {
        'use_crm_shell': True, 'tool_sidebar_title': 'Funding',
        'tool_navigation': [{'key': 'funding', 'label': 'Funding & opportunities', 'items': [
            {'label': 'Opportunity directory', 'url': reverse('academy:funding_directory'), 'svg_path': icon, 'is_active': True},
            *([{'label': 'Import sources', 'url': '#funding-sources', 'svg_path': icon},
            {'label': 'Academy dashboard', 'url': reverse('academy:index'), 'svg_path': icon}] if request.user.is_superuser else []),
        ]}],
        'page': Paginator(opportunities_for_user(request.user, request.GET), 24).get_page(request.GET.get('page')),
        'countries': published.exclude(country='').values_list('country', flat=True).distinct().order_by('country'),
        'funding_types': FundingOpportunity.FundingType.choices, 'audiences': AUDIENCES,
        'source_cards': source_cards, 'manager': manager, 'refresh_form': refresh_form,
        'programme_guides': [
            ('NYDA Grant Programme', 'https://www.nyda.gov.za/Products-Services/NYDA-Grant-Programme.html'),
            ('SEDFA financial support', 'https://www.sedfa.org.za/financial-support/'),
            ('SEDFA Youth Challenge Fund', 'https://www.sedfa.org.za/youth-challenge-fund/'),
            ('TIA funding solutions', 'https://www.tia.org.za/funding-solutions/'),
        ],
        'pagination_query': parameters.urlencode(), 'filters': request.GET,
        'view_mode': view_mode, 'tile_query': tile_parameters.urlencode(),
        'table_query': table_parameters.urlencode(),
        'tender_query': tender_parameters.urlencode(),
    })


@login_required
@require_http_methods(['GET'])
def funding_detail(request, pk):
    opportunity = get_object_or_404(FundingOpportunity, pk=pk, is_published=True)
    FundingOpportunityView.objects.get_or_create(user=request.user, opportunity=opportunity)
    return render(request, 'academy/funding_detail.html', {'opportunity': opportunity, 'use_crm_shell': True})


@login_required
@require_http_methods(['POST'])
def funding_viewed(request, pk):
    opportunity = get_object_or_404(FundingOpportunity, pk=pk, is_published=True)
    FundingOpportunityView.objects.get_or_create(user=request.user, opportunity=opportunity)
    return JsonResponse({'opportunity_id': opportunity.pk, 'unread_count': unseen_opportunities(request.user).count()})


@login_required
def funding_csv_template(request):
    if not is_academy_manager(request.user):
        raise PermissionDenied
    output = io.StringIO()
    csv.writer(output).writerow(FUNDING_CSV_HEADERS)
    response = HttpResponse(output.getvalue(), content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="funding-opportunities-template.csv"'
    return response
