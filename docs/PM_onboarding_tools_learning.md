# PM onboarding, tools and learning changes

Public company and mentor signup now ask for username, email and password confirmation. Email verification remains required. New accounts must complete their profile before using business pages or APIs. Existing mentors with incomplete required profiles must also complete them. The profile contains company matching fields or mentor fields, with academic discipline required for academic mentors and industry sector for industry mentors. Coordinates remain optional; the location picker follows longitude.

Platform administrators can open Accounts > Platform companies > Configure tools and assign courses. Company tool limits cap the staff permissions the company owner grants. A company restriction applies to the owner too; platform superusers retain access. Existing companies retain their available tools until an explicit restriction is saved. This supplies access controls for tiers; it does not add billing or payment collection. Existing staff overrides and history are preserved.

SME Bot has a separate permission from financial AI Insights, available in team tool controls and company tool limits. The Academy now includes the floating widget. Saved diagnostic answers are supplied only for the current learner and company. Greetings and thanks receive conversational replies without needing matching business records. Follow-ups retain topic context, retrieve fresh facts, and recheck permissions. Model-backed explanations still require an available configured model and worker.

My Learning includes enrolled courses at zero progress. Platform course assignment enrols all currently active non-mentor company members and preserves existing progress. Staff invited later can be assigned by saving the course assignment again. Course modules accept PDFs through the configured Django storage backend and embed them below lesson text. YouTube video lessons retain the existing validated embed support. Resource previews now open real files rather than demo worksheets. Mentorship and funding/tenders use the Academy navigation.

## Deployment

Apply migrations with the deployment Python environment:

```powershell
python manage.py migrate
python manage.py seed_learner_resources
```

The resource seed is idempotent and adds external links to two reviewed PDF guides with planning worksheets from SCORE and ILO. It does not replace existing resources. Restart application and background worker processes after deploying, and collect static files using the usual deployment workflow.

Local SQLite migrations and resource seeding were run. No remote deployment, commit or push was performed.

## Validation limits

Django system checks and migration consistency checks passed. Staff permissions, profile gating, company ceilings, enrolment assignment, PDF serialization, conversational replies, follow-up context and diagnostic privacy have automated coverage. Browser layout and a real model response still require a running application/model environment. The local Ollama endpoint at port 11434 was unavailable during this change.

Focused validation: 74 tests ran; 73 passed. The remaining failure is the existing business participation test expecting globally shared events, while the current event API filters by owning company. Event access logic was unchanged in this work. The broader legacy Academy suite was interrupted after exposing additional fixture/policy mismatches; it is not a passing release check.


## AI readiness and event-test resolution

Administration now includes an AI readiness button. Clicking it queues a synthetic conversation check through the existing AI worker. Green means the default bot model returned a nonempty answer through that worker within the past five minutes. Red means unchecked, failed, timed out or expired; the explanation identifies the condition. Checking shows an amber button and polls for completion. It does not send business records or download a model. Only platform administrators may run or view these checks. Pending/recent checks are coalesced to limit repeated model calls.

The older event-capacity test was updated to match the established company-only event API and newer isolation tests. It now checks same-company capacity, idempotency and cancellation, plus rejection of cross-company registration and listings. Event visibility in production code was not changed.

The AI worker now checks the independent bot permission for page-bot jobs as well as at submission, preventing ordinary staff with bot access from being blocked by the separate financial AI permission.

Latest focused validation supersedes the earlier failed run: all 82 tests passed, including the corrected event-capacity test, readiness success/failure/staleness/isolation checks, and ordinary staff background bot execution. JavaScript syntax checks passed. Live model inference remains dependent on an available Ollama service; readiness test responses were mocked.


## Final local page and widget verification

All 86 focused tests passed, including the authenticated page smoke tests covering the principal business pages and seeded detail/edit pages. The desktop/mobile widget browser test passed with no page script errors; it covers chat, history, follow-ups, background restoration and settings save using intercepted APIs. The standalone Tasks, Inventory, Marketing and Invoicing layouts now include the shared widget exactly once. Profile and account-management workspaces can use the general assistant; authentication, password-reset, API and Django admin URLs remain excluded from conversational page context. Printable documents retain their print layout.

Company administrators can configure bots at `/academy/bot-settings/` with bot management permission even when financial AI Insights is locked. Company entitlements, staff access, per-workspace enabled flags, capabilities, instructions, model and source restrictions continue to apply.

These checks establish local page rendering and the tested workflows. They do not establish full production end-to-end readiness: the deployed model and worker, SMTP, production storage URLs/embeds and deployment migrations still need verification in the VPS environment.

Git staging and commit were blocked by this session's read-only `.git` permission (`index.lock: Permission denied`). No commit or push was made. `deploy/commit_pm_release.ps1` stages only the reviewed PM release files and commits using Blessing-Mbalaka <bjmbalaka@gmail.com>; it prints the subsequent push command without running it.

## Superadmin navigation follow-up

The Academy sidebar previously showed Manage team accounts to superusers without
direct links to the platform-wide company and user pages. Superusers now see
Manage companies and Platform accounts in the Academy and CRM sidebars. The
profile sidebar and the platform company, company tools/courses and platform
account pages retain these navigation links. Company owners retain their team
controls and do not receive these platform navigation entries. Existing server
permission checks still apply to direct requests.

Focused navigation checks were added in `apps/core/test_platform_navigation.py`
and included in the PM release commit helper. Whitespace checks passed. The
runtime test invocation was blocked by automatic approval review after an
unexpected HTTPS telemetry attempt to a Visual Studio endpoint with an unknown
payload; no passing runtime result is claimed for this follow-up. These edits
have not been committed, pushed or deployed in this session.

## Networking sidebar

Find SMEs is now named Networking and appears directly below Business Tools in
the Academy and profile sidebars, using the shared outline globe icon. Its tile
has been removed from Business Tools. The CRM link, directory page heading and
tool-access display label use the same name; the existing `/find-smes/` route,
data and `find_smes` permission key are preserved. Users without access do not
receive the sidebar link. Existing navigation assertions have been updated and
included in the release helper. Runtime tests have not been rerun following the
earlier automatic approval rejection; these changes still need runtime validation.

## Return to the Academy dashboard

The shared sidebar and top bar now link directly to `/academy/#dashboard` with
the label Back to Dashboard. The top-bar button is available even when the
sidebar is collapsed. Tasks, Inventory, Marketing and Invoicing use the same
destination; Academy retains its existing Dashboard navigation. Return links
use local URL reversing so the same templates work locally and on production.
Mobile top bars retain an accessible arrow button with a title and label.
Existing navigation assertions now check the dashboard destination, including
the Networking page. Runtime validation remains outstanding as described above.
