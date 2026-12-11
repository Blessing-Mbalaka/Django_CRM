from django.urls import path
from django.contrib.auth import views as auth_views
from . import views, verification_views, invitation_views, tool_access_views, company_login
from apps.companies import views as company_views

app_name = 'accounts'
from apps.academy import matching_views

urlpatterns = [
    path('platform-companies/<int:pk>/tools/', tool_access_views.company_plan_access, name='company_plan_access'),
    path('select-company/', company_login.select_company, name='select_company'),
    path('mentors/invitations/<uuid:token>/', matching_views.invitation_response, name='mentor_invitation_response'),
    path('mentors/approaches/<str:token>/', matching_views.approach_response, name='mentor_approach_response'),
    path('team/<int:pk>/tools/', tool_access_views.user_tool_access, name='user_tool_access'),
    path('invitations/<str:token>/', invitation_views.accept_invitation_view, name='accept_invitation'),
    path('team/<int:pk>/invitation/', invitation_views.invitation_action, name='invitation_action'),
    path('verification-required/',verification_views.verification_required,name='verification_required'),
    path('verify-email/<str:token>/',verification_views.verify_email,name='verify_email'),
    path('company-deactivated/',company_views.company_deactivated,name='company_deactivated'),
    path('integrations/',company_views.company_integrations,name='company_integrations'),
    path('integrations/<str:provider>/',company_views.company_integrations,name='integration_provider'),
    path('platform-companies/',company_views.platform_companies,name='platform_companies'),
    path('platform-companies/<int:pk>/status/',company_views.company_status,name='company_status'),
    path('login/',            views.login_view,           name='login'),
    path('mentors/login/', views.login_view, {'mentor': True}, name='mentor_login'),
    path('mentors/verification-required/', verification_views.verification_required, {'mentor': True}, name='mentor_verification_required'),
    path('mentors/password-reset/', views.MentorPasswordResetView.as_view(), name='mentor_password_reset'),
    path('mentors/password-reset/sent/', auth_views.PasswordResetDoneView.as_view(template_name='accounts/password_reset_done.html', extra_context={'mentor_login': True}), name='mentor_password_reset_done'),
    path('mentors/password-reset/complete/', auth_views.PasswordResetCompleteView.as_view(template_name='accounts/password_reset_complete.html', extra_context={'mentor_login': True}), name='mentor_password_reset_complete'),
    path('mentors/password-reset/<uidb64>/<token>/', views.MentorPasswordResetConfirmView.as_view(), name='mentor_password_reset_confirm'),
    path('mentors/register/', views.register_view, {'mentor': True}, name='mentor_register'),
    path('team/<int:pk>/status/', views.company_user_status_view, name='company_user_status'),
    path('register/', views.register_view, name='register'),
    path('platform-users/', views.platform_users_view, name='platform_users'),
    path('team/', views.company_users_view, name='company_users'),
    path('logout/',           views.logout_view,          name='logout'),
    path('profile/',          views.profile_view,         name='profile'),
    path('change-password/',  views.change_password_view, name='change_password'),

    # ── Password Reset Flow (emails printed to console in dev) ──────────────
    path(
        'password-reset/',
        views.CompanyPasswordResetView.as_view(),
        name='password_reset',
    ),
    path(
        'password-reset/sent/',
        auth_views.PasswordResetDoneView.as_view(
            template_name='accounts/password_reset_done.html',
        ),
        name='password_reset_done',
    ),
    path(
        'password-reset/<uidb64>/<token>/',
        views.CompanyPasswordResetConfirmView.as_view(),
        name='password_reset_confirm',
    ),
    path(
        'password-reset/complete/',
        auth_views.PasswordResetCompleteView.as_view(
            template_name='accounts/password_reset_complete.html',
        ),
        name='password_reset_complete',
    ),
]

