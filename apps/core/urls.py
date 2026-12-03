from django.urls import path
from . import views
from django.http import JsonResponse
from django.db import connection, DatabaseError


def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
    except DatabaseError:
        return JsonResponse({'status': 'unavailable'}, status=503)
    return JsonResponse({'status': 'ok'})

app_name = 'core'

urlpatterns = [
    path('healthz/', health, name='health'),
    path('',          views.dashboard_view, name='dashboard'),
    path('dashboard/', views.dashboard_view, name='dashboard_alt'),
]
