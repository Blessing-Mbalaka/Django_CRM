from django.contrib.auth.views import redirect_to_login
from django.contrib.auth import logout
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import redirect
from django.utils.cache import patch_cache_control

from .tenancy import company_context


class CompanyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def process_view(self, request, view_func, view_args, view_kwargs):
        from apps.accounts.access_policy import can_access_app
        user = request.user
        # Token identities were checked and scoped before DRF dispatch.
        if not user.is_authenticated and getattr(request, 'company_token', None):
            user = request.company_token.user
        module = getattr(getattr(view_func, 'cls', view_func), '__module__', '')
        app = module.split('.')[1] if module.startswith('apps.') else ''
        model_admin = getattr(view_func, 'model_admin', None)
        if model_admin is not None:
            app = model_admin.model._meta.app_label
        elif request.path == '/admin/autocomplete/':
            app = request.GET.get('app_label', '')
        if module == 'apps.ai.page_bot_api':
            app = 'bot'
        method = request.method
        if module == 'apps.ai.page_bot_api' and method == 'POST' and request.path == '/api/v1/ai/studio/page-bots/conversations/':
            method = 'GET'  # A private conversation never changes business records.
        if user.is_authenticated and not can_access_app(user, app, method):
            if request.path.startswith('/api/'):
                return JsonResponse({'detail': 'Your role does not allow access to this workspace.', 'code': 'role_access_denied'}, status=403)
            return HttpResponseForbidden('Your role does not allow access to this workspace. Contact your company administrator.')

    def __call__(self, request):
        session_user_id = request.session.get('_auth_user_id')
        user = request.user
        if not user.is_authenticated and request.path.startswith('/api/'):
            from rest_framework.authentication import TokenAuthentication
            from rest_framework.exceptions import AuthenticationFailed
            try:
                auth = TokenAuthentication().authenticate(request)
            except AuthenticationFailed:
                auth = None
            if auth:
                user, request.company_token = auth
                # Scope early, but let DRF perform token authentication itself.
                # Setting Django's session user here would incorrectly trigger
                # SessionAuthentication's CSRF checks for token-only API writes.
        company = user.company if user.is_authenticated else None
        request.company = company
        if request.path == '/accounts/company-deactivated/':
            return self.get_response(request)
        inactive = company if company and not company.is_active else None
        if not user.is_authenticated and session_user_id:
            # Session-version revocation may already have invalidated the user.
            # Inspect only the server-stored session identity, never a URL code.
            from apps.accounts.models import User
            account = User.all_companies.select_related('company').filter(pk=session_user_id).first()
            if account and not account.company.is_active:
                inactive = account.company
        if inactive or (user.is_authenticated and not company):
            if request.path == '/accounts/logout/':
                return self.get_response(request)
            if request.session.get('_auth_user_id'):
                logout(request)
            if request.path.startswith('/api/'):
                return JsonResponse({'detail':'Your company has been deactivated. Contact support.','code':'company_deactivated'},status=403)
            if inactive:
                request.session['deactivated_company_name'] = inactive.name
            return redirect('accounts:company_deactivated')
        verification_public = request.path.startswith(('/accounts/mentors/verification-required/','/accounts/invitations/','/accounts/verification-required/','/accounts/verify-email/','/accounts/logout/','/accounts/company-deactivated/','/static/'))
        if user.is_authenticated and not user.has_verified_access and not verification_public:
            if request.path.startswith('/api/'):
                return JsonResponse({'detail':'Verify your email before accessing the apps.','code':'email_verification_required'},status=403)
            pending_id = user.pk
            if request.session.get('_auth_user_id'):
                logout(request)
            request.session['verification_user_id'] = pending_id
            return redirect('accounts:mentor_verification_required' if hasattr(user,'mentor_profile') else 'accounts:verification_required')
        mentor = getattr(user, 'mentor_profile', None) if user.is_authenticated else None
        mentor_incomplete = mentor and not all([user.first_name, user.last_name, mentor.expertise, mentor.biography, mentor.location, mentor.technical_expertise, mentor.experience, mentor.years_of_experience is not None, mentor.academic_discipline if mentor.mentor_type == 'academic' else mentor.industry_sector])
        if user.is_authenticated and (user.profile_completion_required or mentor_incomplete) and not request.path.startswith(('/accounts/profile/', '/accounts/logout/', '/accounts/change-password/', '/static/', '/media/')):
            if request.path.startswith('/api/'):
                return JsonResponse({'detail': 'Complete your profile before continuing.', 'code': 'profile_completion_required'}, status=403)
            return redirect('accounts:profile')
        # Only signed provider callbacks can select their target company.
        if request.path.startswith('/growth/webhooks/'):
            from .models import Company
            code = request.GET.get('company', 'original')
            company = Company.objects.filter(slug=code, is_active=True).first()
            if not company:
                return HttpResponseForbidden()
            request.company = company
        public = request.path == '/healthz/' or request.path.startswith(('/accounts/', '/api/', '/static/', '/growth/webhooks/'))
        if not public and not user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        with company_context(company):
            response = self.get_response(request)
            if user.is_authenticated:
                patch_cache_control(response, private=True, no_store=True)
            if getattr(response, 'streaming', False):
                content = response.streaming_content
                def stream():
                    with company_context(company):
                        yield from content
                response.streaming_content = stream()
            return response
