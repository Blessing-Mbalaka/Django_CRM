$ErrorActionPreference = 'Stop'
$releaseRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $releaseRoot
if ((& git branch --show-current) -ne 'main') { throw 'Switch to main before preparing this release.' }
& git diff --cached --quiet
if ($LASTEXITCODE -ne 0) { throw 'There are already staged changes. Review or unstage them before running this script.' }
$releaseFiles = @(
    'apps/academy/admin.py',
    'apps/academy/business_diagnostic.py',
    'apps/academy/funding_views.py',
    'apps/academy/management/commands/seed_learner_resources.py',
    'apps/academy/management_serializers.py',
    'apps/academy/matching_views.py',
    'apps/academy/migrations/0016_coursemodule_resource_file.py',
    'apps/academy/models.py',
    'apps/academy/readiness_views.py',
    'apps/academy/serializers.py',
    'apps/academy/tests/test_ai_readiness.py',
    'apps/academy/tests/test_business_workflows.py',
    'apps/academy/tests/test_navigation.py',
    'apps/academy/urls.py',
    'apps/academy/views.py',
    'apps/accounts/access_policy.py',
    'apps/accounts/forms.py',
    'apps/accounts/migrations/0013_user_profile_completion_required_companytoolaccess.py',
    'apps/accounts/models.py',
    'apps/accounts/test_pm_workflows.py',
    'apps/accounts/tool_access_views.py',
    'apps/accounts/urls.py',
    'apps/accounts/views.py',
    'apps/ai/page_bot_api.py',
    'apps/ai/test_page_bots.py',
    'apps/companies/admin.py',
    'apps/companies/middleware.py',
    'apps/core/context_processors.py',
    'apps/core/test_platform_navigation.py',
    'apps/core/test_navigation.py',
    'apps/core/tests.py',
    'apps/billing/test_workspace.py',
    'apps/inventory/tests.py',
    'apps/tasks/tests.py',
    'apps/find_smes/tests.py',
    'apps/find_smes/views.py',
    'deploy/commit_pm_release.ps1',
    'docs/PM_onboarding_tools_learning.md',
    'functionalities/ai/jobs.py',
    'functionalities/ai/page_bots.py',
    'functionalities/ai/readiness.py',
    'functionalities/crm_core/navigation.py',
    'static/sme/academy/js/academy-admin-schema.js',
    'static/sme/academy/js/academy-admin.js',
    'static/sme/academy/js/course-page.js',
    'static/css/sme_brand.css',
    'templates/academy/index.html',
    'templates/accounts/company_plan.html',
    'templates/accounts/login.html',
    'templates/accounts/profile.html',
    'templates/accounts/register.html',
    'templates/find_smes/index.html',
    'templates/ai/_page_bot.html',
    'templates/ai/page_bots.html',
    'templates/billing/workspace.html',
    'templates/companies/platform_companies.html',
    'templates/inventory/inventory.html',
    'templates/marketing/index.html',
    'templates/tasks/board.html',
    'templates/partials/_crm_sidebar.html',
    'templates/partials/_navbar.html'
)
foreach ($releaseFile in $releaseFiles) {
    if (-not (Test-Path -LiteralPath $releaseFile)) { throw "Release file missing: $releaseFile" }
}
& git add -- $releaseFiles
if ($LASTEXITCODE -ne 0) { throw 'Git could not stage the release files.' }
& git diff --cached --stat
if ($LASTEXITCODE -ne 0) { throw 'Could not inspect staged changes.' }
& git -c user.name=Blessing-Mbalaka -c user.email=bjmbalaka@gmail.com commit -m 'Improve SME onboarding, platform controls and dashboard navigation'
if ($LASTEXITCODE -ne 0) { throw 'Commit did not complete. Review the Git output.' }
& git log -1 --format='%h %s%nAuthor: %an <%ae>'
Write-Host 'Commit created. To push when ready, run: git push origin main'
