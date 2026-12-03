from django.urls import path
from . import views
from .registry_api import my_business
app_name='find_smes'
urlpatterns=[path('',views.index,name='index'),path('my-business/',views.registry_page,name='my-business'),
    path('api/my-business',my_business,name='my-business-api'),path('api/<path:path>',views.endpoint,name='api')]
