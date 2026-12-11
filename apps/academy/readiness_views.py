from datetime import timedelta
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from apps.ai.models import AIJob
from apps.companies.models import Company
from functionalities.ai.readiness import model_for, status


@login_required
@require_http_methods(['GET', 'POST'])
def ai_readiness(request):
    if not request.user.is_superuser:
        raise PermissionDenied('Platform administrator access is required.')
    if request.method == 'POST':
        with transaction.atomic():
            Company.objects.select_for_update().get(pk=request.user.company_id)
            model = model_for(request.user)
            recent = AIJob.all_companies.filter(company_id=request.user.company_id, kind='readiness',
                created_at__gte=timezone.now()-timedelta(seconds=30)).exists()
            pending = AIJob.all_companies.filter(company_id=request.user.company_id, kind='readiness',
                status__in=['queued', 'running', 'retrying'], created_at__gte=timezone.now()-timedelta(minutes=3)).exists()
            if not recent and not pending:
                AIJob.objects.create(company_id=request.user.company_id, requested_by=request.user,
                    kind='readiness', payload={'model':model})
    response = JsonResponse(status(request.user))
    response['Cache-Control'] = 'private, no-store'
    return response
