"""Short-lived company selection after password validation."""
from django.contrib.auth import login
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .models import User

SESSION_KEY = 'pending_company_login'
BACKEND = 'apps.accounts.backends.EmailOrUsernameBackend'


def start_selection(request, users):
    target = request.POST.get('next') or request.GET.get('next') or ''
    if not url_has_allowed_host_and_scheme(target, {request.get_host()}, require_https=request.is_secure()):
        target = ''
    request.session.cycle_key()
    request.session[SESSION_KEY] = {
        'expires': timezone.now().timestamp() + 300,
        'accounts': {str(user.pk): user.get_session_auth_hash() for user in users},
        'next': target,
    }
    return redirect('accounts:select_company')


@never_cache
@require_http_methods(['GET', 'POST'])
def select_company(request):
    if request.user.is_authenticated:
        return redirect('academy:index')
    pending = request.session.get(SESSION_KEY, {})
    if pending.get('expires', 0) <= timezone.now().timestamp():
        request.session.pop(SESSION_KEY, None)
        return redirect('accounts:login')
    accounts = pending.get('accounts', {})
    users = User.all_companies.filter(pk__in=accounts, is_active=True, company__is_active=True).select_related('company')
    choices = [user for user in users if user.has_verified_access and
               constant_time_compare(accounts[str(user.pk)], user.get_session_auth_hash())]
    if not choices:
        request.session.pop(SESSION_KEY, None)
        return redirect('accounts:login')
    if request.method == 'POST':
        selected = next((user for user in choices if str(user.pk) == request.POST.get('account')), None)
        if selected:
            request.session.pop(SESSION_KEY, None)
            login(request, selected, backend=BACKEND)
            return redirect(pending.get('next') or 'academy:index')
    return render(request, 'accounts/select_company.html', {'choices': choices},
                  status=400 if request.method == 'POST' else 200)
