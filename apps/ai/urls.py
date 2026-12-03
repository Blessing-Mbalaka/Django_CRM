from django.urls import path
from . import views

app_name = "ai"

urlpatterns = [
    path('studio/<slug:section>/', views.studio_view, name='studio-section'),
    path('studio/', views.studio_view, name='studio'),
    path("", views.insights_view, name="insights"),
]
