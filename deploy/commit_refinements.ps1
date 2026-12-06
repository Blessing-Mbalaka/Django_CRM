param([switch]$PlanOnly)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)

function Invoke-Git {
    & git @args
    if ($LASTEXITCODE -ne 0) { throw 'Git failed. No subsequent commit or push was attempted.' }
}

$commits = @(
    @{
        Paths = @(
            'apps/academy/admin.py','apps/academy/api_views.py','apps/academy/event_import.py',
            'apps/academy/funding_views.py','apps/academy/management_serializers.py',
            'apps/academy/management_views.py','apps/academy/models.py','apps/academy/permissions.py',
            'apps/academy/views.py','apps/academy/tests/test_event_directory.py',
            'apps/academy/tests/test_owner_boundaries.py',
            'apps/academy/migrations/0015_academyevent_company_alter_academyevent_slug_and_more.py',
            'apps/accounts/models.py','apps/accounts/migrations/0012_alter_employeeinvitation_role_alter_user_role.py',
            'apps/ai/studio_api.py','apps/ai/views.py','apps/core/context_processors.py',
            'apps/find_smes/views.py','functionalities/crm_core/navigation.py',
            'static/sme/academy/css/admin.css','static/sme/academy/js/academy-admin.js',
            'static/sme/academy/js/event-calendar.js','static/sme/ai/studio.js',
            'templates/academy/index.html','templates/admin_panel/dashboard.html',
            'templates/ai/studio.html','templates/find_smes/index.html',
            'tests/browser/test_administration_sidebar.cjs'
        )
        Body = @'
Restrict platform administration and isolate company event calendars

Company owners previously shared Academy administration privileges and a global
event calendar. Restrict Academy catalogue management, mentor onboarding/imports,
funding imports and AI configuration mutations to platform superusers. Preserve
company owners' team management, role assignment and ordinary AI Studio access.

Give events company ownership and unique slugs within each company. Existing
events remain with the original company through the migration default. Scope
event reads, edits, registration lookups and CSV upserts to the signed-in company,
including superusers; provide owners with an event-only editor and CSV imports.

Move grouped Administration options into the main sidebar with SVG icons. Add
Academy navigation to profile/password-change pages, label owners as Company
Owner, hide platform funding links, and retire My Business/duplicate CSV links
while retaining the superuser import on Find SMEs.

Validate updates without treating an existing record as a new unique-constraint
candidate. Cover cross-company access, owner/platform permissions, event import
updates and rollback, account sidebars and the JavaScript navigation contract.
'@
    },
    @{
        Paths = @(
            '.env.production.example','apps/accounts/forms.py','apps/accounts/views.py',
            'apps/accounts/test_password_links.py','apps/companies/emailing.py',
            'apps/companies/notifications.py','apps/companies/management/commands/run_email_worker.py',
            'apps/companies/management/commands/check_email_delivery.py',
            'apps/companies/tests/test_transactional_notifications.py','jbs_crm/settings/base.py',
            'templates/accounts/_password_reset_form.html','templates/accounts/password_reset_confirm.html',
            'templates/accounts/emails/mentor_password_reset.html','templates/accounts/emails/mentor_password_reset.txt'
        )
        Body = @'
Queue password resets, reduce email latency and preserve company branding

When asynchronous delivery is enabled, persist rendered password reset messages
in the existing transactional outbox instead of waiting for SMTP in the web
request. The worker retries failures, cancels expired links and removes reset
token bodies after SMTP acceptance. Keep synchronous delivery available when
background delivery is disabled.

Prioritise account-link messages and reduce idle queue polling from 30 seconds
to a configurable five seconds. Add a one-batch worker option and read-only email
diagnostics showing branding, queue states and SMTP acceptance timing without
printing recipients, credentials or reset tokens.

Use each account's registered company name for business and mentor reset email
branding. Render reset forms for both anonymous and signed-in users; retain the
mentor-specific recovery route for invalid links.

Test fresh, expired, tampered and reused links, initial password creation,
signed-in reset rendering, background queue delivery, retries, token redaction
and company isolation. Live SMTP delivery still requires verification on the VPS.
'@
    },
    @{
        Paths = @('deploy/commit_refinements.ps1','deploy/redeploy_refinements.sh','docs/CRM_Refinements_Release.md')
        Body = @'
Document and script the CRM refinements release

Provide explicit commit groups using Blessing-Mbalaka's requested Git identity,
run focused Django and JavaScript checks before staging, and push main without
force. Refuse pre-existing staged changes and abort on failed checks.

Document the two migrations and provide a VPS update command that refuses tracked
local changes, verifies the pushed commit, takes and validates a PostgreSQL
backup, rebuilds the application, applies migrations/collectstatic through the
release service, and checks SMTP connectivity, delivery diagnostics and HTTPS.

No secrets, local environment files, account credentials or database backups are
included in the release commits.
'@
    }
)

if ($PlanOnly) {
    foreach ($commit in $commits) { Write-Output $commit.Body; Write-Output ('Files: ' + $commit.Paths.Count) }
    return
}

$branch = & git branch --show-current
if ($branch -ne 'main') { throw 'Switch to the reviewed main branch before running this release script.' }
$staged = & git diff --cached --name-only
if ($LASTEXITCODE -ne 0 -or $staged) { throw 'Resolve the existing Git staging area before running this script.' }
$trackedEnvironments = & git ls-files -- .demo-venv 312venv
if ($trackedEnvironments) { throw 'Virtual environments are tracked. Run: python deploy/repair_large_file_push.py --apply --push' }

$python = Join-Path (Get-Location) '.demo-venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'The tested .demo-venv Python environment is missing.' }
$previousDatabase = $env:DATABASE_URL
try {
    $env:DATABASE_URL = 'sqlite:///:memory:'
    & $python manage.py test apps.accounts.test_password_links apps.accounts.test_invitations apps.accounts.test_mentor_identity apps.accounts.test_tool_access apps.academy.tests.test_owner_boundaries apps.academy.tests.test_event_directory apps.companies.tests.test_integrations_and_mail apps.companies.tests.test_transactional_notifications --noinput
    if ($LASTEXITCODE -ne 0) { throw 'Django tests failed.' }
    & $python manage.py makemigrations --check --dry-run
    if ($LASTEXITCODE -ne 0) { throw 'Migration checks failed.' }
} finally { $env:DATABASE_URL = $previousDatabase }
& node tests/browser/test_administration_sidebar.cjs
if ($LASTEXITCODE -ne 0) { throw 'Sidebar checks failed.' }
foreach ($script in @('static/sme/academy/js/academy-admin.js','static/sme/academy/js/event-calendar.js','static/sme/ai/studio.js')) {
    & node --check $script
    if ($LASTEXITCODE -ne 0) { throw "JavaScript syntax check failed: $script" }
}
Invoke-Git -c core.safecrlf=false diff --check

foreach ($commit in $commits) {
    $commitPaths = $commit.Paths
    Invoke-Git add -- @commitPaths
    & git diff --cached --quiet
    if ($LASTEXITCODE -eq 0) { continue }
    if ($LASTEXITCODE -ne 1) { throw 'Could not inspect staged changes.' }
    $bodyFile = [System.IO.Path]::GetTempFileName()
    try {
        [System.IO.File]::WriteAllText($bodyFile, $commit.Body, [System.Text.UTF8Encoding]::new($false))
        Invoke-Git -c user.name=Blessing-Mbalaka -c user.email=bjmbalaka@gmail.com commit --author 'Blessing-Mbalaka <bjmbalaka@gmail.com>' --file $bodyFile
    } finally { Remove-Item -LiteralPath $bodyFile -ErrorAction SilentlyContinue }
}
Invoke-Git push origin main
Invoke-Git log -3 --format='%h %s'
Write-Output 'Push succeeded. Run the VPS redeployment command in docs/CRM_Refinements_Release.md.'
