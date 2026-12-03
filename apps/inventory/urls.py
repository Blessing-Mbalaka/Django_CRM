from django.urls import path

from . import views
from . import scan_views

app_name = 'inventory'
urlpatterns = [
    path('', views.inventory_view, name='inventory'),
    path('scan/', scan_views.scan_lookup, name='scan_lookup'),
    path('scan/<uuid:scan_id>/', scan_views.scan_item, name='scan_item'),
    path('labels/<uuid:scan_id>/', scan_views.item_label, name='item_label'),
    path('labels/<uuid:scan_id>/qr.png', scan_views.item_qr, name='item_qr'),
]

