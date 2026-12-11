from django.urls import path

from . import readiness_views, views, calendar_views, matching_views, funding_views


app_name = 'academy'

urlpatterns = [
    path('bot-settings/', views.bot_settings, name='bot_settings'),
    path('administration/ai-readiness/', readiness_views.ai_readiness, name='ai_readiness'),
    path('funding/', funding_views.funding_directory, name='funding_directory'),
    path('funding/csv-template/', funding_views.funding_csv_template, name='funding_csv_template'),
    path('funding/<int:pk>/', funding_views.funding_detail, name='funding_detail'),
    path('funding/<int:pk>/viewed/', funding_views.funding_viewed, name='funding_viewed'),
    path('mentors/', matching_views.mentor_matching, name='mentor_matching'),
    path('mentors/sme-profile/', matching_views.matching_profile, name='sme_matching_profile'),
    path('mentors/<int:pk>/', matching_views.matching_profile, name='mentor_matching_profile'),
    path('', views.academy_index, name='index'),
    path('mentor-calendar/', calendar_views.mentor_calendar, name='mentor_calendar'),
    path('certificates/<uuid:verification_id>/', views.certificate_detail, name='certificate'),
]
