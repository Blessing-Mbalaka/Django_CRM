from django.urls import path

from . import views,workspace_views

app_name = 'billing'

urlpatterns = [
    path('', workspace_views.workspace, name='invoices'),
    path('api/state/', workspace_views.state, name='workspace_state'),
    path('api/customers/', workspace_views.customers, name='workspace_customers'),
    path('api/customers/<int:pk>/', workspace_views.customer, name='workspace_customer'),
    path('api/invoices/', workspace_views.invoices, name='workspace_invoices'),
    path('api/invoices/<int:pk>/', workspace_views.invoice, name='workspace_invoice'),
    path('api/invoices/<int:pk>/email/', workspace_views.email_invoice, name='workspace_invoice_email'),
    path('api/invoices/<int:pk>/<str:action>/', workspace_views.invoice_action, name='workspace_invoice_action'),
    path('api/payments/', workspace_views.payments, name='workspace_payments'),
    path('api/reports/', workspace_views.reports, name='workspace_reports'),
    path('api/profile/', workspace_views.profile, name='workspace_profile'),
    path('api/settings/', workspace_views.settings, name='workspace_settings'),
    path('business/logo/', workspace_views.logo, name='workspace_logo'),
    path('invoices/<int:pk>/print/', workspace_views.print_invoice, name='workspace_print'),
]

