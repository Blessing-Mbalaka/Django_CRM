from django.urls import path, include
from rest_framework.routers import DefaultRouter
from . import studio_api
from . import compliance_api
from . import library_api
from . import maturity_api
from . import page_bot_api

router = DefaultRouter()
router.register('domains', library_api.DomainViewSet, basename='ai-domain')
router.register('jobs', library_api.JobViewSet, basename='ai-job')
router.register('agents', studio_api.AgentViewSet, basename='ai-agent')
router.register('workflows', studio_api.WorkflowViewSet, basename='ai-workflow')
router.register('sources', studio_api.SourceViewSet, basename='ai-source')
router.register('websites', studio_api.WebsiteViewSet, basename='ai-website')
router.register('maturity-evidence', studio_api.EvidenceViewSet, basename='ai-maturity-evidence')
router.register('runs', studio_api.RunViewSet, basename='ai-run')
router.register('turnover-declarations', compliance_api.DeclarationViewSet, basename='ai-turnover')
router.register('compliance-records', compliance_api.ComplianceRecordViewSet, basename='ai-compliance-record')
router.register('compliance-rules', compliance_api.RuleViewSet, basename='ai-compliance-rule')
router.register('business-data-revisions', compliance_api.RevisionViewSet, basename='ai-business-revision')

urlpatterns = [
    path('page-bots/configuration/', page_bot_api.configurations, name='page-bot-configuration'),
    path('page-bots/company-profile/', page_bot_api.company_context, name='page-bot-company-profile'),
    path('page-bots/context/', page_bot_api.context, name='page-bot-context'),
    path('page-bots/conversations/', page_bot_api.conversations, name='page-bot-conversations'),
    path('page-bots/conversations/<int:pk>/', page_bot_api.conversation_detail, name='page-bot-conversation'),
    path('page-bots/activity/', page_bot_api.activity, name='page-bot-activity'),
    path('business-profile/', compliance_api.business_profile, name='ai-business-profile'),
    path('maturity-assessment/', maturity_api.assessment, name='ai-maturity-assessment'),
    path('maturity-profile/', maturity_api.profile, name='ai-maturity-profile'),
    path('maturity-setup/', maturity_api.setup, name='ai-maturity-setup'),
    path('business-profile/refine/', compliance_api.refine_business_description, name='ai-business-refine'),
    path('import-business-details/', compliance_api.import_business_details, name='ai-import-business'),
    path('compliance-assessment/', compliance_api.compliance_assessment, name='ai-compliance-assessment'),
    path('configuration/', studio_api.configuration, name='ai-configuration'),
    path('configuration/test-gemini/', studio_api.test_gemini, name='ai-test-gemini'),
    path('context/', studio_api.studio_context, name='ai-context'), path('', include(router.urls))]
