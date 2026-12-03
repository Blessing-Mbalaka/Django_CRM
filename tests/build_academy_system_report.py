"""Build a standalone illustrated HTML report from completed local test evidence."""
import base64
import html
import json
import re
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'docs/uat/academy-system-2026-11-17'
browser = json.loads((OUT/'browser-results.json').read_text(encoding='utf-8'))
full = (OUT/'automated-tests.txt').read_text(encoding='utf-8-sig')
targeted = (OUT/'final-targeted-tests.txt').read_text(encoding='utf-8-sig')
assert browser['status'] == 'PASS', 'Browser acceptance must pass before publishing the report.'
assert re.search(r'^OK\s*$', full, re.M), 'The full backend test run has not passed.'
assert re.search(r'^OK\s*$', targeted, re.M), 'The final targeted test run has not passed.'
count, elapsed = re.search(r'Ran (\d+) tests in ([\d.]+)s', full).groups()
target_count = re.search(r'Ran (\d+) tests', targeted).group(1)
esc = html.escape
tested_at = datetime.fromisoformat(browser['timestamp'].replace('Z','+00:00')).astimezone(ZoneInfo('Africa/Johannesburg')).strftime('%d %B %Y, %H:%M SAST')

def table(headers, rows):
    return '<div class="table-wrap"><table><thead><tr>'+''.join(f'<th>{esc(str(h))}</th>' for h in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join(f'<td>{esc(str(v))}</td>' for v in row)+'</tr>' for row in rows)+'</tbody></table></div>'

captions = [
 ('01-green-login.jpg','Green branded sign-in','The company-code login has no demo credential cards. This screenshot was taken before entering a password.'),
 ('02-alpha-dashboard.jpg','Alpha business dashboard','A generated Alpha owner signs in through the real account form. The business name comes from the authenticated company.'),
 ('03-event-registration-after-refresh.jpg','Saved event registration','The registration badge remains after a full browser reload. Cancellation was also exercised and verified after reload.'),
 ('04-community-post-and-colleague-reply.jpg','Saved discussion and colleague reply','A colleague in the same business sees the saved post and replies. The reply remains after reload.'),
 ('05-bravo-company-isolation.jpg','A separate Bravo community','Bravo sees its own company discussion and does not receive the private Alpha post. A forged company-code query was also checked.'),
 ('06-learner-booking-after-refresh.jpg','Persisted learner booking','The Alpha learner sees the saved topic and request status after reloading the page.'),
 ('07-mentor-cross-business-acceptance.jpg','Assigned mentor acceptance','A mentor in a separate practice can accept an explicitly assigned Alpha booking without receiving ordinary Alpha business access.'),
 ('08-private-mentor-conversation.jpg','Private conversation persistence','The assigned mentor sees the learner’s saved message after reloading. Backend tests also verify messages in the opposite direction and denial to outsiders.'),
 ('09-booking-cancelled.jpg','Saved booking cancellation','Cancellation persists, closes further messaging for that booking, and frees its exact start-time slot. Existing conversation history remains available to participants.'),
 ('10-business-application-page.jpg','Business application access','All six primary application landing pages returned HTTP 200. This is landing-page evidence, not a claim that every commercial transaction was browser-tested.'),
 ('11-mobile-community.jpg','Mobile community view','The saved business discussion page was checked at a 390-pixel viewport.'),
 ('12-platform-mentor-management.jpg','Platform mentor review','Approved and pending applications are visible to the reviewer. Mentor creation and funding import controls are hidden in this section; the API separately denies mentor creation.'),
 ('13-platform-account-controls.jpg','Platform account controls','The platform reviewer can see account activation controls across companies. Account revocation and cross-business permission rules are covered by automated security tests.'),
]
gallery = ''
for filename, title, description in captions:
    data = base64.b64encode((OUT/'screenshots'/filename).read_bytes()).decode('ascii')
    gallery += f'<figure id="{esc(filename[:2])}"><figcaption><h3>{esc(title)}</h3><p>{esc(description)}</p></figcaption><img loading="lazy" src="data:image/jpeg;base64,{data}" alt="{esc(title)}"></figure>'

workflow_rows = [(row['name'], row['status']) for row in browser['workflows']]
application_rows = [(row['name'], row['url'], row['status']) for row in browser['applicationPages']]
boundary_rows = [
 ('Business identity','Unique company code resolves the account at login. Subsequent requests use the authenticated account’s Company foreign key.','Changing URL parameters or company headers does not switch identity.'),
 ('People and operational records','Scoped to the signed-in business; roles further restrict allowed actions.','An Alpha administrator does not gain Bravo staff or business data.'),
 ('Community','Posts and replies belong to one business.','Colleagues can participate; another business cannot read or forge a reply into it.'),
 ('Mentorship','Bookings belong to the learner’s business. Read/write access is limited to the learner and assigned mentor.','A mentor may belong to another practice. Even same-business colleagues cannot read the private conversation.'),
 ('Events and learning catalogues','Published catalogue entries are shared; registrations and learning activity belong to the signed-in business/account.','A shared event has one global capacity; each account sees only its own registration state.'),
 ('Platform management','Explicit original-company platform manager permission.','A newly registered business owner is not a platform manager, staff user or superuser.'),
]
seed_rows = [
 ('uat-alpha','UAT Alpha Bakery','owner, colleague','Private discussion/reply; accepted sample mentor booking and conversation.'),
 ('uat-bravo','UAT Bravo Services','owner, colleague','Separate private discussion/reply and requested sample mentor booking.'),
 ('uat-mentors','UAT Mentor Practice','mentor, pending','Approved visible mentor and hidden pending applicant.'),
 ('original','Existing platform workspace','uat.reviewer','Namespaced acceptance reviewer; existing accounts are preserved.'),
]
gap_rows = [
 ('Release security','HTTP remains as requested. Configure free HTTPS before treating login as secure; replace the weak local SECRET_KEY.','The live server was not changed. TLS certificates can be free; transport encryption is still necessary for safe real credentials.'),
 ('Account onboarding','Verify email ownership, configure/test real SMTP and password-reset delivery, and add registration/reset/participation abuse limits.','Current self-registration signs in immediately; local console/test mail does not demonstrate real delivery.'),
 ('Administration','Add immutable audit records, staff MFA and recovery/incident procedures.','Account changes and mentor approval work, but production auditability and second-factor protection remain outstanding.'),
 ('Remaining academy previews','Persist or redesign diagnostic submissions, profile/preference changes and some practical activities/reflections. Replace illustrative growth/funding/resource copy where appropriate.','The requested bookings/events/community actions are saved. Other page-state actions are still explicitly identified in productionreadiness.md.'),
 ('Appointment scheduling','Define durations, working hours, overlap rules, rescheduling and completion policy.','The current constraint reserves an exact mentor/start-time pair; it is not a calendar availability engine.'),
 ('Notifications/integrations','Add confirmed email/SMS delivery, meeting/calendar invitations and any external event attendance integration.','The tests create app records and private app messages. No external notices, invitations, charges or payments were sent.'),
 ('Database/load','Run concurrent last-seat registrations and booking load tests on the intended production database; review database and private-media infrastructure.','Sequential tests pass. SQLite does not provide PostgreSQL-style row locks; no production throughput guarantee is made.'),
 ('Operating capacity','Verify backups/restores, establish monitoring and dependency maintenance, and monitor disk headroom.','An initial low/free-zero disk warning no longer reproduced at the final check (about 16.7 GB free). No unrelated user files were removed.'),
 ('Coverage/deployment','Repeat the release acceptance on the deployed server and update older standalone browser scripts that use removed demo cards.','The six application pages were opened locally; the backend suite is broader. Every transaction, browser/device, real provider and deployment setting was not exhaustively tested.'),
 ('Minor warning','Investigate the generic resource 404 console warning and existing unordered-pagination warnings.','No JavaScript exception or server 5xx was observed in the passing browser journey. These warnings were not treated as proof of a failed business workflow.'),
]

css = '''
*{box-sizing:border-box}p,td,code,a{overflow-wrap:anywhere}section,figure,.table-wrap{min-width:0}body{margin:0;background:#f2f6f3;color:#19372c;font:16px/1.55 system-ui,Segoe UI,sans-serif}
header{background:#103d2b;color:white;padding:50px max(24px,calc((100vw - 1120px)/2))}header p{color:#d9e9df;max-width:880px}
main{max-width:1168px;margin:auto;padding:28px 24px 64px}h1{font-size:36px;line-height:1.15;margin:10px 0}h2{font-size:26px;margin:0 0 14px}h3{font-size:20px;margin:0 0 8px}
section,figure{background:white;border:1px solid #dce7df;border-radius:16px;padding:26px;margin:22px 0;break-inside:avoid}figure{padding:18px}figure img{width:100%;height:auto;border:1px solid #e1e8e3;border-radius:10px;display:block}figure:has(img[alt="Mobile community view"]) img{max-width:390px;margin:auto}
.eyebrow{font-size:12px;letter-spacing:.16em;text-transform:uppercase}.pill{display:inline-block;background:#deeee3;color:#164c30;padding:6px 12px;border-radius:999px;font-weight:700;font-size:13px}.metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:22px 0}.metric{background:white;border:1px solid #dce7df;padding:20px;border-radius:14px}.metric strong{display:block;font-size:30px}.metric span{font-size:14px;color:#526c60}.notice{border-left:5px solid #cf9856;background:#fffbef;padding:16px;border-radius:6px}.table-wrap{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px}th,td{text-align:left;vertical-align:top;padding:13px;border-bottom:1px solid #dfe9e2}th{background:#edf4ef;font-weight:700}td:first-child{font-weight:600}a{color:#1e6446}code{background:#edf4ef;padding:2px 5px;border-radius:4px;font-size:13px}.small{font-size:14px;color:#536b60}nav a{display:inline-block;margin:4px 16px 4px 0}figcaption p{margin-top:0;color:#536b60}footer{font-size:13px;text-align:center;color:#657d70}
@media(max-width:700px){h1{font-size:28px}.metrics{grid-template-columns:repeat(2,1fr)}main{padding:18px 12px}section{padding:18px}header{padding:30px 20px}}
@media print{header{background:white;color:#103d2b;padding:20px}header p{color:#19372c}body{background:white}main{padding:0}section{border-radius:0}nav{display:none}figure{page-break-before:always}.metrics{grid-template-columns:repeat(4,1fr)}}
'''
document = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>SME system verification report — 17 November 2026</title><style>{css}</style></head><body>
<header><span class="eyebrow">SME ecosystem · local system verification</span><h1>Real participation, with business boundaries</h1><p>Bookings, mentor conversations, event registrations and company discussions now save through authenticated APIs. This report records the evidence, the limits of the testing, and what remains before a production release.</p><span class="pill">PASS · local acceptance</span><p class="small" style="color:#d9e9df">Browser evidence: {esc(tested_at)} · Africa/Johannesburg · Local server: {esc(browser['base'])}</p></header>
<main><nav><a href="#verdict">Verdict</a><a href="#boundaries">Business filtering</a><a href="#data">Seeded accounts</a><a href="#coverage">Test coverage</a><a href="#remaining">Still outstanding</a><a href="#screenshots">Screenshots</a></nav>
<div class="metrics"><div class="metric"><strong>{count}</strong><span>backend tests passed</span></div><div class="metric"><strong>{target_count}</strong><span>final follow-up checks passed</span></div><div class="metric"><strong>{len(browser['workflows'])}</strong><span>browser workflow groups passed</span></div><div class="metric"><strong>{len(captions)}</strong><span>screenshots embedded</span></div></div>
<section id="verdict"><h2>What the result means</h2><p>The requested academy participation workflows work with real signed-in business accounts in this local build. State was verified after full page reloads, not only immediately after a button click. Mentor assignment provides a narrow exception to company isolation so that a mentor in another practice can answer an assigned learner.</p><p class="notice"><strong>This is not an unrestricted production sign-off.</strong> The remote deployment was not updated. HTTP is retained at the owner’s request. Transport security, deployment secrets, verified onboarding, audit/MFA, operational readiness and remaining preview screens still require work.</p><p>Corrections include global event-capacity counting, assigned cross-business mentor access, authenticated authors/senders, hidden-reply filtering, booking cancellation and exact-slot uniqueness. Repeat testing also caught and fixed a validator that incorrectly prevented the same company from rebooking its cancelled slot. Mentor management now hides the inappropriate creation/import controls.</p></section>
<section id="boundaries"><h2>How company filtering works</h2><p>A company code is the sign-in identifier; the stable Company record is the data boundary. Company ownership is derived from the session account or API token. A client-supplied code does not select another company.</p>{table(['Area','Rule','Practical effect'],boundary_rows)}<p class="small">Test accounts with duplicate usernames in different businesses are intentional. Roles decide permitted actions inside a business; they do not replace business ownership.</p></section>
<section id="data"><h2>Seeded local acceptance data</h2>{table(['Company code','Business','Accounts','Saved examples'],seed_rows)}<p>The local-only <code>seed_academy_uat</code> command also creates events, a short learning path/course, a diagnostic, and illustrative resource/funding entries. It preserves changed passwords and refuses to run with DEBUG=false. Browser journeys add namespaced discussions/bookings as evidence; they are not real customer activity.</p><p><strong>Sign-in details:</strong> read the private <code>.academy-uat-credentials.json</code> file in the workspace. Passwords are excluded from this report and Git. Never deploy this credential file or use these acceptance accounts for live customers.</p></section>
<section id="coverage"><h2>Tests and evidence</h2><p><strong>Backend:</strong> {count} tests passed in {elapsed} seconds. <strong>Final follow-up:</strong> {target_count} checks passed after the seed and repeat-booking refinements. These sets overlap and must not be added as unique tests. Django system checks, migration-drift checks and whitespace checks also passed.</p>{table(['Browser workflow group','Result'],workflow_rows)}<h3>Negative and boundary checks</h3><p>Tests reject forged learner/sender/company fields, outsider conversation access, past booking times, self-booking, unapproved mentors, duplicate active exact-start slots, repeated mentor responses, full/past/unpublished event registrations, and replies to unavailable/locked posts. They verify cancellation/history behavior, released slots, global capacity, same-business colleagues, API token access for an assigned mentor, hidden replies and account/session revocation.</p><h3>Primary business application pages</h3>{table(['Application','Route','HTTP status'],application_rows)}<p class="notice">These six browser checks verify landing-page access. They do not certify every invoice, stock movement, project, campaign, customer or document operation. The full backend suite additionally covers representative operational, security, learning, management and provider behavior. External providers use fixtures/mocks; no live emails, SMS, calendar invitations, payments or charges were sent.</p><h3>Reproducible evidence</h3><p>See <a href="automated-tests.txt">full backend log</a>, <a href="final-targeted-tests.txt">final targeted log</a>, and <a href="browser-results.json">browser result JSON</a>. The runner is <code>tests/browser/test_academy_business_workflows.cjs</code>. Run it only on disposable local/UAT data. Older standalone browser scripts using demo-login cards were not counted as passing.</p><p class="small">The passing browser run recorded {len(browser['errors'])} JavaScript/server-5xx errors and {len(browser.get('consoleErrors',[]))} console resource warning(s). Existing unordered-pagination warnings are recorded in the backend log. Production concurrency, full accessibility, provider delivery and every supported browser were not tested.</p></section>
<section id="remaining"><h2>What is still missing</h2>{table(['Area','Outstanding work','Limit or consequence'],gap_rows)}<p>Use the root <code>productionreadiness.md</code> for the deployment sequence and HTTPS/mail settings. Back up and verify restoration before live migrations. Migration 0008 adds cancellation and the unique active mentor/start-time constraint; resolve legacy duplicate active slots before applying it. Local backups were retained; unrelated user changes and files were preserved.</p></section>
<section id="screenshots"><h2>Illustrated workflow record</h2><p>The following screenshots are embedded in this HTML file, so the report can be read without separate image downloads. They show generated UAT data in the local app. Screen state is evidence of the stated workflow, not proof of every unshown action.</p></section>{gallery}
<footer>SME local system verification · 17 November 2026 · Production deployment remains a separate release step.</footer></main></body></html>'''
(OUT/'system-report.html').write_text(document,encoding='utf-8')
summary = {'backend_tests':int(count),'backend_seconds':float(elapsed),'targeted_tests':int(target_count),'browser_status':browser['status'],'browser_workflow_groups':len(browser['workflows']),'screenshots':len(captions),'application_pages':len(browser['applicationPages']),'deployment':'local only','report':'system-report.html'}
(OUT/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
print(json.dumps(summary))
