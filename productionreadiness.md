# SME production readiness

Updated: 28 November 2026.

Latest login and deployment validation: see [Company_Email_Login_Deployment.md](docs/Company_Email_Login_Deployment.md). The full regression run remains blocked by execution-environment telemetry review; do not treat the earlier test results below as a full pass for this revision. Production SECRET_KEY and PUBLIC_APP_URL require attention.

## Current status

Account hardening and real bookings, event participation, company discussions, replies and mentor conversations are implemented locally and tested. This is not a claim that every academy screen is ready for production. The remote server has not been updated by this change. HTTP remains unchanged at the owner's request; HTTPS guidance is below.

## Accounts and business boundaries

- Sign-in uses email and a hashed password. Matching accounts in multiple companies require a short-lived company selection after password validation. Demo credential cards and autofill are removed in development and production. The published shared demo password is rejected by the authentication backend.
- Business registration at `/accounts/register/` creates a separate Company and its first administrator in one transaction. The administrator is not Django staff, a superuser, or an academy platform manager. Business and mentor registrants remain signed out until email verification is completed.
- Each business has a stable database Company ID and an automatically generated internal identifier (`Company.slug`). Existing company migrations backfill legacy business records into the original company. Keep the foreign key as the security boundary; do not duplicate a mutable code string on every table.
- After authentication, CompanyMiddleware obtains business ownership from the session user or API token user. A query parameter or business header cannot switch that identity. ORM managers scope ordinary business queries, and model validation rejects cross-business relationships.
- Learning catalogues, resources, funding, events, and approved mentor profiles are shared platform content. Enrolments, submissions, certificates, bookings, forum activity, and operational application records are business-owned.
- `/accounts/team/` lets a business administrator invite employees by email, select their company role, and explicitly activate/deactivate accounts. Employees set their own passwords through invitation acceptance. Administrators cannot disable themselves or platform superusers.
- Original-company administrators can use `/accounts/platform-users/` to manage account activation across businesses. Other companies receive 403, regardless of URL/query manipulation.
- Deactivation rotates the account's session version and deletes API tokens. This applies to model saves from the old staff/admin screens too. Reactivation does not revive old sessions or tokens; users sign in again. Bulk SQL/QuerySet updates bypass model hooks: operational tools must use `user.save()` when changing access.
- Failed login attempts are throttled using shared database records: 10 failures per email/account or 50 per remote address in 15 minutes. Responses use HTTP 429 and Retry-After. The address comes from REMOTE_ADDR, not an untrusted forwarded header. Configure the trusted proxy accordingly. LoginAttempt contains hashed abuse keys, no passwords, and is deliberately global security telemetry rather than business data. Old attempts are removed during failure recording.
- All existing sessions will need to sign in again after the session hash change.

## Mentor applications and Manage Academy

- `/accounts/mentors/register/` creates a mentor account, a practice workspace, and a pending profile. Mentors sign in with email and password after email verification and before approval but are not published or granted management rights.
- Original-company platform managers review Mentor applications in `/academy/#manage`. Approval and directory visibility are separate controls. Both must be enabled, and the user and business must be active, for a mentor to appear in the directory or receive a new booking.
- Mentor creation through the management API is disabled. The user identity is read-only. Managers edit, approve, hide, or remove applications instead of importing/assigning arbitrary user IDs.
- Removal checks usage across every business before deleting shared content. This avoids ignoring another business's bookings, enrolments, diagnostic submissions or event registrations.
- Removal preserves booking history: a profile with existing bookings is hidden rather than deleted. Profiles without bookings can be deleted.
- Existing imported profiles become unapproved when migration 0007 runs; review them explicitly. They are not silently treated as approved applications.
- All 19 Manage API collections enforce platform management permission on the server. Changing the `#manage` fragment only changes browser navigation and cannot grant API access. Business administrators and ordinary users cannot publish global content by changing the business code in a URL.

## Saved academy participation

- Booking requests are saved with the signed-in learner and their business, regardless of submitted learner/company fields. Approved active mentors may accept or decline only their assigned requests. Learners can cancel their own requested or accepted booking; cancelled slots become available again.
- A database constraint prevents two requested/accepted bookings for the same mentor at the same exact scheduled start time, across all businesses. Past times, inactive/unapproved mentors and self-booking are rejected. This is an exact-start-time rule, not a duration-based calendar or availability scheduling engine.
- An accepted booking opens a private conversation. Only its learner and assigned mentor may read/send messages. A mentor can belong to a different business: this narrow participant exception never grants access to the learner's other company data. Messages remain owned by the learner's company and sender IDs are taken from authentication.
- Event registration and cancellation are saved for the signed-in account. Re-registering is idempotent, capacity is counted across all businesses, and past/unpublished/full events reject new registrations. The registration badge is reloaded from the API after refresh. Registration is internal to this app; external meeting providers are not contacted.
- Community posts and replies are saved to the signed-in business. Colleagues can read and reply; other businesses cannot use a company-code query parameter to read or post into that community. The author is always the signed-in account. Hidden replies are excluded; hidden/locked discussions reject new replies.
- Published events, mentors and learning content are shared catalogues. People, ordinary business records and community activity are company-filtered. Private mentorship access is narrower than a company filter: colleagues cannot read a learner's conversation just because they belong to the same business.
- These browser actions now call the APIs, show validation errors, and reload saved state. Displayed user text is escaped. Activity is verified again after a full page refresh.

## Seeded local acceptance data

Run `python manage.py seed_academy_uat` only in local development. It creates `uat-alpha`, `uat-bravo`, and `uat-mentors`, with owners/colleagues, an approved mentor, a pending applicant, a namespaced platform reviewer, two events, private discussions/replies, sample booking states/messages, and learning/diagnostic/resource/funding records. Re-running preserves changed passwords and does not duplicate the participation records. The command refuses DEBUG=false.

Local account details are in `.academy-uat-credentials.json`, which is excluded from Git. Keep this file private and never deploy it. These are generated local test credentials, not renewed demo cards or a production onboarding method. Use real self-registration for live businesses and mentors. The existing operational sample-data commands and backend tests also cover commercial transactions; this new local seed focuses on academy acceptance workflows.

The browser runner is `tests/browser/test_academy_business_workflows.cjs`. It uses the existing local Chrome browser and Playwright (available in the bundled runtime through NODE_PATH or CRM_PLAYWRIGHT_MODULE), reads the private acceptance credential file, and saves its evidence under `docs/uat/academy-system-2026-11-17/`. Set CRM_TEST_BASE_URL to an explicitly disposable local/UAT server; never point this write test at production.

## System SMTP, company API management and company suspension

Implemented locally on 17 November 2026. The SMTP variable names follow the recommendation engine's `.env.example`; no credentials were copied from another project and the existing `.env` values were not replaced.

### Fill the mail values next

Use the system-email section in `.env.example` as the reference and add the real values to the private `.env`:

```dotenv
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=your-smtp-host
EMAIL_PORT=587
EMAIL_HOST_USER=your-system-mail-account
EMAIL_HOST_PASSWORD=your-mail-password
EMAIL_USE_TLS=True
EMAIL_USE_SSL=False
EMAIL_TIMEOUT=10
DEFAULT_FROM_EMAIL=SME Ecosystem <your-system-address@example.com>
PUBLIC_APP_URL=http://127.0.0.1:5051
```

Restart the application after changing environment values. Development otherwise keeps its console backend; choosing the SMTP backend explicitly allows a real local mail test. Use the real public origin for PUBLIC_APP_URL on deployment. Port 465 normally uses SSL=True and TLS=False; enable only one mode. The configuration check rejects both being enabled together. See [Django's SMTP email settings](https://docs.djangoproject.com/en/6.0/topics/email/).

System mail uses Django multipart text + HTML, with the business name in the HTML header/footer and sender display name. The actual sender address remains the configured system address. Password reset messages are company branded and scoped, and links use PUBLIC_APP_URL when supplied. Marketing email now dispatches through `smtp_email`, not the Twilio Email API. Twilio is still optional for SMS; no Twilio email credentials are required.

After the SMTP values were supplied, Gmail accepted the explicitly requested company-branded test email. Inbox receipt remains a separate user confirmation. An offline example is `docs/uat/smtp-company-email-preview.html`. Once the values and recipient are supplied, the explicit one-message test is:

```text
python manage.py test_system_email --company uat-alpha --to your-recipient@example.com
```

Replace the example recipient. SMTP acceptance is not proof of inbox delivery; check receipt/spam separately. Review any queued marketing email before running its scheduler with live credentials. Company-branded registration, mentor approval, booking-update and event-confirmation emails are now implemented; see the transactional email section below. Calendar invitations remain unimplemented. Existing historical bookings/users are not automatically backfilled with emails.

### Company API management

- Existing public-facing 'Get API key' prompts are removed from Marketing. No API secrets are embedded in page configuration.
- `COMPANY_INTEGRATIONS_UI_ENABLED=False` keeps `/accounts/integrations/` hidden for now. Enable it deliberately when ready. Company administrators then see the link on their team page and manage only their own SMS, WhatsApp, Facebook and Instagram credentials. System SMTP stays centrally configured through `.env`.
- Before enabling, set `COMPANY_INTEGRATION_ENCRYPTION_KEY`. Generate it once with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Keep it separate, private and backed up with an appropriate recovery process. Do not replace it blindly: losing it makes saved credentials unreadable. [Fernet provides authenticated encryption](https://cryptography.io/en/stable/fernet/).
- The dependency `cryptography==50.0.2` and migration `companies.0002_companyintegration` are required. That migration has been applied locally after backup. Install project requirements before deploying the code.
- Saved values are encrypted and bound to both company and provider. They are never redisplayed. Blank fields retain existing values; clearing removes the saved values. Disabling or clearing an override does not silently use another business's credentials. Do not enable credential entry over public HTTP; the current flag remains off.
- Provider adapters resolve credentials from the active company context, including scheduled dispatch and signed webhook handling. Only the original platform company may fall back to paid/social identities in the global environment. New businesses do not inherit those identities. System SMTP is intentionally shared.
- The page shows a company-specific callback URL. Live SMS/Meta callbacks must use the public HTTPS origin and the correct company code; signatures are validated with that company's credentials. A signature from the original company cannot update another company's delivery record.
- Superadmins/original-company platform administrators use `/accounts/platform-companies/` to review all companies and API configuration status, without seeing plaintext credentials. The link is on the Platform accounts page. 'Saved' or environment values present does not mean live credentials have been verified.

### Company activation and deactivation

The platform company page provides explicit activation/deactivation controls. It protects the original platform workspace and the operator's own company from accidental lockout. Ordinary company administrators cannot access these controls or alter another business's configuration.

Deactivating a company preserves its business records and individual user statuses, rotates all its users' session versions, and revokes API tokens. Existing browser sessions are redirected to `/accounts/company-deactivated/` with 'Your company has been deactivated'. Valid sign-in attempts for that company reach the same notice; incorrect passwords retain a generic login error. API access is denied; API tokens revoked by the action remain invalid. Reactivation requires fresh login and does not revive old tokens/sessions. Unaffected companies continue operating.

Scheduled dispatch checks company status before contacting a provider. Already-accepted external sends cannot be recalled by suspending the company. Changes through `Company.save()` apply the revocation behavior; direct SQL/bulk changes bypass save hooks and must not be used operationally for company access changes.

Current evidence: `docs/uat/smtp-company-full-tests.txt` records the full 288-test pass; `docs/uat/company-integration-tests.txt` records 17 focused mail/integration/company-control checks. The focused checks use in-memory mail or mocked provider calls, not live SMTP/Twilio. Browser evidence and four screenshots are in `docs/uat/company-administration-2026-11-17/`: company suspension/reactivation, unaffected-company access, hidden configuration prompts, and an offline HTML email preview passed with no browser/server errors.

## Deployment sequence

1. Back up the live database and uploaded media, and verify a restore before migrations. Preserve the existing original-company mapping. Never replace production with the local SQLite database.
2. Deploy these sources using the existing deployment process. Select a maintained Python environment with the pinned project dependencies.
3. Run `python manage.py migrate --plan`, review it, then `python manage.py migrate`. New migrations are accounts 0005 (login attempts/session version) and academy 0007 (mentor approval) and 0008 (booking cancellation and unique active mentor slots), in addition to the existing business ownership migrations. Before 0008, review and resolve any legacy duplicate active mentor/start-time records; preserve their history rather than deleting records blindly.
4. Run `python manage.py retire_demo_accounts` to preview accounts still using the published shared password. Establish a real administrator first (for initial platform setup, use `python manage.py createsuperuser` with a unique username and strong password; the default workspace is `original`), then run `python manage.py retire_demo_accounts --apply` to disable those accounts, invalidate passwords and sessions, and revoke API tokens while preserving data. Review separately any other seeded accounts whose passwords were changed. Demo seeding with `seed_users` is blocked when DEBUG is false.
5. Run `python manage.py collectstatic --noinput` and restart all application workers. Review pending mentor profiles and enable only approved profiles.
6. Configure a unique SECRET_KEY, explicit ALLOWED_HOSTS, trusted CSRF origins, real mail delivery, backups, process supervision, and application error monitoring. Do not expose development DEBUG pages or runserver on the public server.
7. Validate two real businesses: duplicate usernames in different businesses, separate application data, forbidden cross-business record IDs, fresh login after deactivation/reactivation, password reset isolation, and direct Manage API denial for non-platform users.

## HTTP now and free HTTPS later

HTTP is being retained as requested. It transmits credentials and session cookies without transport encryption and must not be described as a secure production login deployment. Do not enable the existing HTTPS-only production profile against an HTTP-only public endpoint: secure cookies will not be sent and SSL redirect can break access. Use a separate reviewed staging configuration for an interim HTTP environment, with DEBUG false, until TLS is installed; do not weaken the HTTPS production profile to make HTTP work.

SSL/TLS certificates do not need to be purchased. [Let's Encrypt provides certificates without a fee](https://letsencrypt.org/docs/faq/). A domain name and hosting may have their own costs.

When ready:

1. Point the chosen domain at the server. Check the hosting provider's automatic HTTPS support, or use a supported ACME client such as Certbot with the reverse proxy. Follow the [Let's Encrypt setup guidance](https://letsencrypt.org/getting-started/).
2. Serve the public app through HTTPS on port 443 and redirect public HTTP traffic. Keep the application port private behind the proxy. Configure automatic certificate renewal and verify it.
3. Select `DJANGO_SETTINGS_MODULE=jbs_crm.settings.production`. This profile enables HTTPS redirects, secure session/CSRF cookies, eight-hour sessions, browser-close expiry and security headers. Only a trusted proxy may set X-Forwarded-Proto; it must discard client-supplied values.
4. Set ALLOWED_HOSTS and CSRF_TRUSTED_ORIGINS for the real domain. Enable HSTS with subdomains/preload only after confirming every affected subdomain supports HTTPS; the current production profile enables both, so review that policy before deployment.
5. Run `python manage.py check --deploy --settings=jbs_crm.settings.production`, then verify login, logout, password reset links, cookies, mixed content and redirect behavior from a browser. Django requires HTTPS for protecting login sessions: [deployment checklist](https://docs.djangoproject.com/en/6.0/howto/deployment/checklist/).

Production mail configuration reads EMAIL_BACKEND, EMAIL_HOST, EMAIL_PORT, EMAIL_HOST_USER, EMAIL_HOST_PASSWORD, EMAIL_USE_TLS, EMAIL_USE_SSL, EMAIL_TIMEOUT and DEFAULT_FROM_EMAIL. Test delivery and reset completion using a real mailbox; console mail in development does not deliver messages.

## Remaining release blockers and follow-up work

- The academy diagnostic UI remains an illustrative self-check rather than a persisted diagnostic submission. Some activity/reflection/practical output, profile and preference screens still use local page state. Growth charts and funding/resource preview copy remain illustrative, and certificate social sharing is not integrated. These must not be advertised as fully saved/live workflows. The diagnostic step navigation now handles the actual configured step count rather than assuming 13 steps.
- Mentorship scheduling currently reserves an exact start time. Define session duration, working hours/availability, timezone policy, overlap rules, completion/reschedule flows and calendar integrations before promising full appointment scheduling.
- Company-branded emails now cover registration, mentor approval, booking updates and event registrations/cancellations. SMS confirmations, calendar/meeting invitations and external event attendance integration remain outstanding. Changes in another user's session are visible after reload; real-time updates/push notifications are not implemented.
- Exercise simultaneous last-seat registrations on the intended production database. The registration transaction locks the event row where the database supports row locks; local SQLite does not provide PostgreSQL-style row locking. Confirm concurrency/load behaviour and avoid treating sequential capacity tests as a load-test result.
- Community is intentionally private per business. If a cross-business SME network is wanted later, introduce an explicit opt-in sharing/moderation model rather than removing company filters. Add abuse/rate limits for participation APIs and review attachment/moderation requirements.
- Email ownership verification is now required for all users, with signup and resend throttles. Password-reset abuse controls and broader public-registration monitoring still need review. Verification does not replace transport security or staff MFA.
- Add immutable administrative audit records for account activation, role changes, mentor approval and deletion, with actor, target, timestamp and business. Add staff MFA and operational recovery procedures.
- Staff create/edit/delete now requires executive or administrator access; directors cannot promote themselves through staff editing. Self-deactivation and editing/deactivating protected superusers is restricted. Continue auditing direct bulk updates and other extension points that bypass model save hooks.
- Repeat acceptance on the deployed release with two businesses. All six main business application landing pages were browser-checked locally, and the full backend suite passed. This does not mean every commercial transaction was exercised through the browser or that external integrations/live credentials were verified. Older standalone browser scripts that depend on removed demo cards need migration before reuse.
- Review database capacity and concurrent registration behavior, operational monitoring, backup retention, dependency updates, file-upload policy and private media serving on the actual server. The local C: drive temporarily reported critically low/free-zero space during this work; a final check showed about 16.7 GB free. Monitor capacity and retain deployment headroom. No unrelated user files were removed.

## Local validation and system report

- The full application backend suite passed: **276 tests**, approximately 178 seconds (`python manage.py test apps --noinput`). This includes representative business-domain isolation, API lists, private file access, account security, operational modules, learning/certificates, management and provider tests. Provider checks use test fixtures/mocks, not live messages or payments.
- After final seed/UI refinements, **19 targeted tests** passed for the acceptance seed, real business participation and academy pages. The seed is tested for idempotency, password preservation and refusal to run in production.
- Browser acceptance passed seven workflow groups, captured **13 screenshots**, and received HTTP 200 for Invoicing, Inventory, Project Management, Marketing, CRM and Documents. It verified persistence after reload, same-business colleague interaction, other-business denial, assigned cross-business mentor messaging, cancellations, mobile display and management/account screens. No JavaScript exceptions or server 5xx responses were recorded; one generic resource 404 console warning was observed separately.
- Django system checks, migration drift checks and Git whitespace checks passed. The HTTPS production deployment check still reports security.W009 for the weak locally configured SECRET_KEY; replace it before release.
- Read the illustrated report at `docs/uat/academy-system-2026-11-17/system-report.html`. Raw evidence is `automated-tests.txt`, `final-targeted-tests.txt`, `browser-results.json` and the `screenshots/` directory beside it.

Local migrations were applied after backups in `.company-backups`, including migration 0008 for these workflows. The earlier retirement command disabled 21 local accounts using the shared demo password; business data was retained. Browser testing used the generated UAT accounts and the local server, not the remote deployment. Earlier local connection restrictions were resolved by running the local test server/browser with the required network access.

No live credentials, mail passwords or deployment secrets belong in this document.

## Long-page scrolling

The app shell now stays within the viewport, with content scrolling inside the workspace and the header remaining visible. Long management menus and record lists have their own bounded scroll areas. The same content-height behavior applies to Marketing and account/CRM pages. Screen-only styles preserve print layouts; navigation resets the workspace scroll position.

Browser geometry checks passed for Academy courses, management records, mobile Academy, a long Marketing-content fixture and the platform account list. Content regions retain usable height, their scroll positions advance, and the document remains at viewport height. Evidence and viewport-sized screenshots are in `docs/uat/scroll-layout-2026-11-17/`.

## Transactional company-branded emails

Implemented and tested locally on 17 November 2026. `TRANSACTIONAL_EMAILS_ENABLED=True` controls the feature. All messages use the central Django SMTP account and the business name in the sender display/header/footer, with both plain text and HTML. Passwords/API keys are never included.

Notifications now cover:

- Business registration: verification email first; the welcome email follows successful verification, including the business code and username.
- Mentor approval: email on a saved transition from unapproved to approved, including the actual directory visibility. Re-saving an already-approved profile does not send another approval. This applies to both Manage Academy and Django admin edits.
- Booking requests, acceptance, decline and cancellation: separate emails to the learner and assigned mentor, branded with the learner's business. Only the participants receive the booking details; other company users are not copied.
- Event registration and cancellation: email to the signed-in attendee. Repeating an existing registration or cancellation does not send duplicate notifications.

The registration/booking/event emails are hooked into their account/API workflows, not into bulk seed/import operations. Creating seeded historical records does not trigger a mail campaign. The mentor approval transition is enforced in the model save path so both approval interfaces behave consistently.

Migration `companies.0003_emailnotification` creates a company-scoped outbox and was applied locally after a database backup. Notifications are recorded inside the action transaction and are delivered only after commit. A rollback sends no mail. SMTP failure does not undo a successful signup, approval or booking; the safe failure state is retained without server credentials. Normal duplicate requests/workers are guarded by unique event keys and a delivery claim.

On commit, the system attempts delivery immediately. For pending/failed messages, operators can explicitly run:

```text
python manage.py send_pending_notifications --company BUSINESS_CODE --limit 50
```

Only an active company is eligible, with at most three attempts per message. Review recipients before running against old queues. No recurring retry job has been scheduled automatically. A console backend is not considered delivery. Processing records left by a process crash require operator review; SMTP does not provide an exactly-once delivery guarantee, so do not blindly reset them after an uncertain send.

SMTP acceptance is not confirmation of inbox receipt. Bounce/inbox-delivery tracking, broader notification abuse limits, queue monitoring/retention and real-time notification UI remain production follow-up work. Mandatory email ownership verification is implemented below.

Eight explicitly labelled test variants were accepted by Gmail for the user-confirmed test inbox, one attempt each: business registration, mentor approval, booking requested/accepted/declined/cancelled, and event confirmed/cancelled. No actual business registration, approval or booking was performed by the test sender. The exact rendered samples and non-sensitive acceptance summary are saved under `docs/uat/transactional-emails-2026-11-17/`. Never run the whole sample batch again to retry just one failed message.

Focused automated coverage includes company branding, both booking participants, idempotency, post-commit behavior, transaction rollback, escaping, safe SMTP failure/retry and inactive-company suppression. Logs: `docs/uat/transactional-email-tests.txt` and `docs/uat/transactional-email-full-tests.txt`.

The full application suite after transactional email changes passed **303 tests**; all **10 focused notification tests** passed. The configured local app was restarted to load the new email workflows.

## Required email verification — all accounts

Implemented on 17 November 2026. The owner explicitly chose verification for **everyone**, including pre-existing accounts and administrators. No account is grandfathered, and neither an existing email address nor an existing session is proof of verification.

### Access and rollout

- Migration `accounts.0006_user_email_verified_at_user_verification_version_and_more` introduces verified-email identity, timestamp, token version and company-bound verification challenges. Existing populated and blank-email accounts remain unverified; default values do not grant access. `companies.0004_emailnotification_expires_at_and_more` adds expiry/cancellation for verification mail in the outbox. Both migrations were backed up and applied locally.
- New business/mentor registrations no longer log in automatically. They receive a company-branded verification email and land on `/accounts/verification-required/`. The business welcome email moves to successful verification. Mentor approval is separate: verifying an email does not approve or publish a mentor.
- Login, existing sessions and API tokens cannot access the apps or protected account pages before verification. API denial uses `email_verification_required`; browser sessions are signed out and directed to the verification notice. Superusers have no bypass. Company deactivation and individual account deactivation continue to block access independently.
- Changing a user's email removes verification and revokes sessions/API tokens. Profile changes initiate verification at the new address. New team accounts now use the employee invitation flow below: accepting the emailed invitation verifies the recipient address and sets their own password. Verified mentor identity is required before directory listing and new bookings.
- Existing local acceptance accounts are also unverified after this migration. Their `.example.test` addresses are synthetic and cannot receive real verification emails. Do not mark them verified in production to restore convenience. Use an address the operator owns and the recovery command below, or create a new real registration. The synthetic unit-test fixtures model verified users explicitly; this helper is never called by application code or the live seed command.

For an existing account with a missing/incorrect email, an authorized server operator can correct that one address and send a verification link:

```text
python manage.py request_email_verification --company original --username YOUR_ADMIN --email YOUR_REAL_ADDRESS --origin http://127.0.0.1:5051
```

Use the actual company/username and public origin. Omit `--email` to keep the existing address. This command does not verify the account, change its password, grant a role or bypass the gate. The recipient must still confirm the link. `--force` bypasses only the resend cooldown for an intentional operator resend. The company and user must be active.

### Link and resend safeguards

- A cryptographically random token is stored as a hash and bound to the exact user, company, current email and verification version. Links expire in 24 hours. A successful POST consumes the token; replay, tampering, expiry, ownership mismatch and email changes fail.
- GET displays a confirmation page without consuming the link, preventing mail scanners from verifying an account. The confirmation form requires CSRF. Verification pages are not cached and use a same-origin policy; do not log full token URLs in production request/analytics logs.
- Resending invalidates prior challenges and cancels pending/failed old-link emails. There is a 60-second same-address account cooldown and a limit of 20 resend submissions per remote address per hour. Signup is limited to 10 successful registrations per remote address per hour. These counts use shared database telemetry and REMOTE_ADDR, not a client-supplied forwarded header. Login-failure cleanup retains this telemetry for a day so it cannot erase the longer verification limits.
- Resend responses are generic and do not reveal whether an account exists. Password reset does not verify email. No passwords or API credentials are included in verification messages.
- Verification emails use the existing transactional outbox and send after commit. Failed mail remains retryable; expired verification emails are cancelled instead of sent later. After SMTP acceptance, the outbox removes verification-link content while retaining delivery metadata. SMTP acceptance still does not prove inbox receipt.
- Configure PUBLIC_APP_URL to the real public origin before deployment. The requested test uses the local app origin, so its link must be opened on the computer running the app; it is not a verification endpoint deployed to the remote server yet.

### Test evidence

The focused verification checks cover signup gating, mentor approval separation, login/session/token denial, administrator denial, migration of existing populated/blank email accounts, GET-versus-POST semantics, replay/expiry/tampering, email changes, resend cooldown/limits, CSRF, token-hash/outbox retention and password-reset independence. Logs are `docs/uat/email-verification-tests.txt` and `docs/uat/email-verification-full-tests.txt`.

A single labelled test email is sent through `test_email_verification` to the previously confirmed test inbox. It belongs to an isolated passwordless test account, so confirming it cannot verify/unlock any existing business or administrator. It is not a login credential. Existing-account verification requires the account's own verification link.

Validation completed: **319 application tests passed**. The full suite uses a fast password hasher only inside the isolated test process; application password hashing settings remain unchanged. The **16 focused verification tests also passed with the normal password hasher**. Django system checks, migration consistency and whitespace checks passed.

The single requested verification test to `bjmbalaka@gmail.com` was **accepted by SMTP on 17 November 2026**, with one delivery attempt recorded. Inbox receipt must be confirmed by the recipient. No duplicate test or bulk existing-account email was sent. The local application was restarted with the verification gate enabled; this is not a deployment to the remote production server.

Final regression after the mentor verification and resend updates: **82 account/academy tests passed** (docs/uat/email-verification-regression-tests.txt).

Browser verification evidence: `docs/uat/registration-verification-2026-11-17/index.html` contains all 14 screenshots from complete business/mentor registration flows. Both flows pass in Chrome, including denied unverified login and successful verified sign-in. A browser-discovered confirmation issue was fixed by using `Referrer-Policy: same-origin`: this preserves same-origin POST validation while withholding token URLs from external destinations. The screenshot run used a separate database copy and captured emails locally without SMTP sends. The 24 company-isolation tests also passed.


## Employee invitations and role permissions — 17 November 2026

### Administrator and employee workflow

1. A verified company administrator or CEO opens **Company team**, enters the employee name, work email and username, and **selects the role**. General Staff is the default. Administrator/CEO roles can manage company access; Directors can use financial tools. Ordinary business invitations do not grant Django staff/superuser or Academy platform privileges. The reserved original platform workspace retains its existing Admin/CEO platform-management rule; assigning those roles there is privileged platform administration.
2. The account is attached to the administrator's authenticated company. Client-supplied company IDs and Django staff/superuser privilege fields are ignored. Existing email addresses (case-insensitive) or usernames in that company are rejected instead of creating duplicate memberships. Other companies can have their own accounts using the same identity.
3. The account starts with an unusable password and `invitation_pending=True`. No password is chosen by or shown to the administrator. The alternate Staff creation page redirects to Company team, removing the old temporary-password handoff.
4. The company-branded invitation email states the company code, username, assigned role and 3-day validity. The recipient opens the link and enters/ confirms a password. GET does not consume the invitation; acceptance requires a CSRF-protected POST and Django password validation.
5. Acceptance verifies the emailed address, clears the pending gate and saves the employee's password. This is the email ownership confirmation for invited employees; they do not need a second verification email. They remain signed out and must log in normally. Posted role/company values cannot change their administrator-assigned membership.
6. The administrator can **resend** or **cancel** a pending invitation. A resend replaces old links; cooldown is 60 seconds, with at most 30 invitations/replacements per company per hour. Cancel invalidates the link, cancels queued/failed invitation emails and deactivates the pending account. To intentionally re-invite a cancelled account, reactivate it and resend; reactivation alone cannot clear its invitation gate.

### Invitation security and operational behavior

- `accounts.0007_user_invitation_pending_employeeinvitation` was backed up and applied locally. Existing accounts retain their existing verification requirement and are not silently invited or verified.
- Tokens use cryptographic randomness; only hashes are stored in the invitation table. Tokens are bound to user, company, current email, assigned role and verification version. Expired, cancelled, replayed, replaced, email-changed, role-changed and deactivated-account/company links cannot activate access. Company/user/invitation locks serialise acceptance; company membership is immutable.
- Pending invitations cannot gain app access through ordinary email verification, an existing API token, a forced session, or password-reset paths. The invitation gate is separate from the verified-email timestamp. Staff cannot issue invitations; another company's administrator cannot resend or cancel them.
- Invitation mail uses the transactional outbox and sends only after commit. SMTP failure preserves a pending account and a retryable failed outbox record, without claiming inbox delivery. Pending/failed obsolete invitations are cancelled; expired messages are not delivered by the retry worker. After SMTP acceptance, the stored invitation URL is removed from the outbox body. Do not log full invitation URLs in production access/analytics logs.
- Configure `PUBLIC_APP_URL` and SMTP for the deployed service. No new live invitation test email was sent during this change. Browser verification used synthetic users, a separate database copy and locally captured messages.

### Enforced role matrix

| Role | Invite/manage company employees | Payroll | Financial workspaces | Expenses |
| --- | --- | --- | --- | --- |
| Platform superadmin | Yes, within existing platform/company controls | Yes | Yes | Management controls |
| Company Administrator / CEO | Yes, own company | Yes | Yes | Management controls |
| Department Director | No | No | Yes | Management controls |
| Engagement Lead | No | No | No | Own claims only, after an explicit Expenses grant |
| Analyst | No | No | No | Own claims only, after an explicit Expenses grant |
| General Staff | No | No | No | Own claims only, after an explicit Expenses grant |

Financial workspaces covered: accounting/bank statements/journals and financial reports, financial overview/pipeline, invoicing/payments, purchasing/supplier bills, sales orders, products/cost prices, inventory/stock valuation/backups/exports, analytics/business activity, AI financial forecasts, alerts that can contain financial amounts, and department revenue summaries. Access is denied on the server, not just hidden in menus. The same policy covers browser views, direct record URLs, both `/api/` and `/api/v1/`, session/token authentication, DRF permissions and financial model pages in Django admin. A non-financial role's former read access to these tools is intentionally removed.

General Staff, Analysts and Engagement Leads retain Academy, CRM/engagements subject to existing record rules, tasks/projects, their documents, communication tools and existing marketing permissions. Employees can submit/read their own expense claims only after an explicit Expenses grant; other employees' claims return 404 and staff cannot approve or pay claims. No financial/payslip self-service is provided through payroll.

Navigation uses the same server policy, including Academy launchers and the CRM menu. Unknown/custom role values do not receive financial or payroll access. Company isolation and email verification remain independent requirements even for an authorised financial role.

### Remaining work and rollout considerations

- A stock-only employee workspace that hides unit costs/valuations is not implemented. Inventory and products currently expose financial fields, so these complete workspaces are conservatively restricted to financial roles.
- Base roles remain fixed; per-employee View/Manage overrides are now implemented below. Custom named roles and permission templates are not yet implemented. Separate accountant, payroll-only, departmental financial limits and employee payslip self-service need explicit design if required.
- Existing staff/analyst/lead users who previously relied on financial read access will now be denied. Administrators should review legitimate duties and assign Director only when the wider financial access is intended. Do not promote users simply to restore a single stock operation.
- Free-text notes, uploaded documents, marketing budgets and user-entered task/community content are not automatically classified or redacted for financial sensitivity. Users must not place confidential payroll/bank information into broadly accessible notes or attachments. Document/media download access should receive a separate per-document permission audit; company-level file protection alone is not a confidential-document policy.
- SMTP inbox/bounce tracking, distributed production deployment checks and the existing outstanding production items above still apply. This change is implemented locally, not deployed to the remote server.

Evidence: `docs/uat/employee-invitations-2026-11-17/` contains the invitation email preview, admin role selection, employee password/acceptance screenshots, staff tool list, denied payroll/accounting screens and browser results. Automated coverage checks invitation binding/expiry/replay/cancellation/resend, role/company tampering, password and CSRF validation, transaction rollback/SMTP failure, duplicate membership/quota, pending-account bypasses, every sensitive registered API list across all six roles and both API versions, direct record/create denial, page/export/token denial, staff self-promotion denial, and personal expense isolation.

Validation completed for employee invitations and role enforcement: **334 application tests passed**; **15 focused invitation/role tests passed again with the normal password hasher**. The full-suite fast password hasher was confined to its isolated test process; runtime hashing settings remain unchanged. Browser acceptance passed in Chrome, migration consistency and Django system checks passed, and `git diff --check` reported no whitespace errors. Local migration 0007 is applied and the app on port 5051 was restarted with the final implementation. Screenshot gallery: `docs/uat/employee-invitations-2026-11-17/index.html`.


## Per-employee access to multiple tools and whole-application checks — 17 November 2026

### What changed

Marketing was a functional persisted app, but General Staff previously had only read access by design. A verified company administrator/CEO can now open **Company team → Tool access** for an employee and choose independently for each of 19 operational tools: **Role default**, **No access**, **View only**, or **View and manage**. Several tools can be granted simultaneously without changing the employee's base role. Example: Marketing Manage + Project Management Manage + Accounting View + Payroll No access.

Payroll has its own separate permission; granting Accounting, Finance or Marketing never grants Payroll. Existing Admin/CEO payroll defaults remain unless explicitly overridden. Manage includes View. No access overrides the role's usual tool access. Role default deletes the override and restores the base policy. Employee grants do not confer company/user administration, API-key administration, platform permissions, a different company, or ownership of another user's private records. Tool grants are company-wide within that tool, except where existing object rules narrow access (projects, documents, personal expenses).

`accounts.0008_toolaccessaudit_usertoolaccess` adds company-bound grants and a record of who changed each tool from/to which level and when. It was backed up and applied locally. Base role defaults are preserved, including Director read-only department access. Company admins cannot modify another company's users, their own grants, or a platform superadmin through this screen. The grants UI validates all tool names/levels and uses CSRF protection and transactional writes.

Checks apply to both API versions, session/token requests, Django pages, direct financial admin pages and menu/tool visibility. Per-tool overrides are read afresh; revocation takes effect on the next request without requiring re-login. Marketing/Inventory action visibility now uses effective tool access. View-only pages display a notice; task management cannot create a starter board or mutate tasks when read-only. Existing record ownership and expense approval rules still apply: granting Expenses Manage to staff does not grant approval/payment authority or other employees' expense claims.

The isolated `employee-invitation-test-20261117` account `bj.staff` now has explicit **Marketing Manage**, **Project Management Manage**, and **Payroll No access** for the owner's manual testing. Its General Staff role, password, email verification and company membership were not changed. Refresh the existing page to load the new action controls. No other live company employee was granted access and no notification campaign was sent.

### Workflow defects fixed during verification

- Brand Kit and Inventory settings APIs used a hard-coded singleton ID of 1; newer companies now receive/edit their own settings record. The Marketing brand form also loads that company's current record and ID instead of trying to POST a new singleton.
- Tool-specific dropdown endpoints now provide only the necessary reference fields for Payroll user selection, Inventory suppliers, Billing customer selection and Sales/Purchasing references. A delegated user can use that tool without being given unrestricted access to unrelated user, CRM, purchasing or product APIs.
- Assigned project participants can comment on shared cards/subtasks. They cannot rewrite project definitions, delete another participant's comments, or delete attachments they did not upload (board-owner moderation is retained). Owner edits to a project synchronise its shared card title, description, deadline and primary assignee.
- Direct media URLs for task attachments and document versions now check the record's participant/library ownership and effective tool access, rather than only the company file prefix. Revocation cannot be bypassed by retaining a task attachment URL. Generic uploads not associated with these models still require a separate classification/access review.
- Creating a project and immediately adding a task could race the project refresh and create unrelated general work. New-task actions wait for the refresh, and project-detail task creation retains the current project selection. Browser verification confirms the task remains under the project after reload.
- Assigned employees can change a task's status and upload an attachment through the task editor while metadata fields remain read-only for non-owners. This matches server ownership rules. Tool View access blocks modifications independently of participation.

### Test scope and limits

Automated regression covers the application domains: accounts/verification/invitations, company isolation, Academy participation/management, CRM/departments/staff, financial reports and accounting, billing/payments, expenses, products/inventory, purchasing/sales, payroll, tasks/projects/attachments, documents and Marketing integrations/provider adapters. New permission checks exercise View and No access for each mapped API tool, multiple grants on one employee, existing-session/token revocation, company isolation, real delegated Marketing and accounting writes, payroll separation, dropdown independence and project collaboration/attachments.

The Chrome run used a separate local database and synthetic admin/employee/coworker accounts. It verified: multiple simultaneous grants through the real team UI; campaign creation and reload persistence; saving a newer company's Brand Kit; Accounting read-only reads/write denial; payroll denial; project creation, employee assignment and task creation; assigned coworker completion and persistence after reload; immediate revocation on an already-authenticated employee; and all **20 main tool pages** returning successful administrator page loads with no uncaught browser errors or server errors observed during the run. Page smoke checks are not a claim that every button/edge case was manually exercised.

Evidence and screenshots: `docs/uat/tool-access-2026-11-17/`. Tests use synthetic companies. The full suite uses a fast password hasher only in its own test process; the normal application hashing configuration is unchanged. External channel providers are mocked in automated tests. No actual external Marketing message or paid-channel action was triggered by this verification.

### Still outstanding before production sign-off

- Deploy and repeat acceptance against the actual remote server, public URLs, production database/SMTP configuration and each enabled external provider. Local checks are not a remote deployment. Conduct a real backup restore drill and production concurrency/load checks.
- External Marketing send/schedule success depends on valid credentials, recipient consent, provider account readiness and a running delivery scheduler. Campaign/lead/content persistence works without these integrations; missing configuration is not a working live delivery channel. Existing retry/outbox monitoring and inbox/bounce tracking remain operational follow-ups.
- Grants are **per tool**, not arbitrary per-button permissions or multiple custom named roles. Saved permission templates, bulk assignment, time-limited grants, campaign-specific assignment and financial department limits are not implemented. Manage may include financially sensitive actions in that tool, so use View for readers.
- Payroll-only operators can choose employees through a limited dropdown but cannot administer their user accounts. Employee payslip self-service remains unimplemented. Granting a financial tool exposes its financial fields; a stock-only employee view that hides costs/valuations still needs design.
- Project definitions remain board-owner controlled; assigned coworkers update assigned/shared work. Project delete/archive UI and advanced project approval workflows are not implemented. Comment collaboration is tested through the API; a full discussion/thread UI is not part of this change.
- Generic free-text notes and unclassified uploads are not automatically scanned/redacted for confidential financial information. Remaining document/media types and configured production file serving require an access audit; the reverse proxy must not expose private files directly.
- Existing HTTPS, secret management, scheduler, logging, monitoring, password-reset abuse protection and operational readiness items above remain applicable. The system is not declared fully production-ready solely because the automated suite and these local workflows pass.

Academy learning remains available to verified active users and uses its existing participant/platform rules. Academy platform management, employee-role administration and integration-key administration cannot be granted through operational tool overrides. Basic Staff directory access is governed by the existing company/role rules.

Final validation for the multi-tool change: **346 application tests passed**, **12 focused permission/collaboration tests passed with normal password hashing**, and all seven browser workflow groups passed with zero uncaught browser/server errors observed. The 20-page browser pass is a page-load smoke check; the report separates this from API workflow tests and manual save/reload evidence. Django system checks, migration consistency and whitespace checks passed. Final local application restart completed on port 5051. Full report and screenshots: `docs/uat/tool-access-2026-11-17/system-report.html`.


## Invoice frontend integration, stricter Expenses guard and seeded system UAT — 17 November 2026

### Expenses access correction

General Staff, Analysts and Engagement Leads no longer receive Expenses access by default. Expenses now belongs to the sensitive financial tool policy: `/expenses/`, both API versions, direct writes and menu visibility require effective Expenses View/Manage access. Admin/CEO/Director defaults remain authorised. An explicit employee grant still allows only their own claims; it does not grant approval/payment authority or other employees' claims. This supersedes the earlier default personal-claims exception.

The existing `bj.staff` test account now has **Invoicing Manage** and explicit **Expenses No access**, alongside its earlier Marketing/Project Management access. Its role, password and verified email were not changed. No other live company account received new grants. Refresh Academy to see the Invoicing launcher; `/expenses/` should return access denied for that test account.

### Original Invoice app brought into the suite

Source: `C:/Users/Bjmba/Desktop/Python WebApps/Invoice/Invoice`. The original `templates/billing/app.html`, `static/billing/app.css`, `static/billing/app.js`, print/paper layouts and referenced illustration/pattern assets were integrated into `/billing/` under `static/sme/invoicing/`. The original eight-section sidebar, dashboard, customer/invoice forms, payment/report views, business profile and settings design are retained. Integration changes add a return-to-tools link, the suite's POST logout, scoped URLs and effective tool permissions. Source registration/authentication code, database and `.env` were not imported.

The source's per-user financial tables were **not** copied into a separate billing silo. The new UI uses the suite's existing company-owned `Client`, `Invoice`, `InvoiceLine`, `Payment`, number sequence and accounting services. Existing suite data appears in the Invoice app; new customers appear in CRM, payments update the same invoices, and invoices issued by Sales appear here. `BillingCustomer` adds contact/address/VAT details to a canonical CRM client; `InvoicingProfile` stores company-specific legal/banking/logo/default settings. Neither model changes company membership or grants administration.

Migration `billing.0003_invoice_banking_invoice_discount_invoice_terms_and_more` adds profile/contact data, invoice discount/banking/terms and payment method/notes. It was backed up and applied locally. Existing records receive safe defaults. All new tables inherit company ownership. Existing `/api/` and `/api/v1/` billing endpoints remain available; the UI uses the guarded `/billing/api/` contract and protected `/billing/invoices/<id>/print/`.

### Invoice behavior and financial safeguards

- Customer management, multi-line draft/create/edit, duplicate, issue, partial/full payment, reports/date/status filters, profile/settings, preview and browser Print/Save PDF work with persisted company records.
- Only drafts can be edited/deleted. Issued documents cannot be silently rewritten or removed from accounting history. Unpaid invoices without payments can be cancelled; an existing posted invoice journal is reversed transactionally. Invoices with payments are retained and cannot be cancelled through this UI. These deliberate accounting safeguards are stronger than the source standalone app.
- Totals are recomputed on the server from validated decimal line items; posted client totals/company IDs are ignored. Quantities/prices/tax/discount bounds, date ordering, maximum amounts and line count are validated. Invalid requests roll back without partial invoices. Money is rounded consistently per line; the frontend preview follows the same convention.
- The source applies discount **after tax**. This calculation is retained, with discounts posted to a dedicated active `SALES-DISCOUNT` expense account when a chart of accounts is configured. Journal debits/credits remain balanced, including the discount. The business should review this discount/tax treatment for its accounting policy; this implementation is not tax-policy certification.
- Drafts reserve a company-specific invoice number. Issuing preserves that number; sequences cannot be moved backwards through settings. Duplicate invoices receive a new number. Prefixes remain company-specific.
- Payments cannot exceed the outstanding amount, predate the issue date or be dated in the future through this workspace. Payment recording uses the suite's transactional invoice/payment and ledger services. "Paid" is derived from recorded payments and remaining balance, not a freely editable status.
- Financial summaries use the configured company reporting currency. Existing invoices in other currencies remain visible with their own currency labels but are not added to the reporting-currency totals; a notice explains the exclusion. Currency changes are blocked when incompatible invoices exist. No foreign-exchange conversion is performed.
- The source Email button opens an email composition client; WhatsApp opens a prepared chat link. The source Send/mark-unpaid action issues the invoice; it does **not** confirm SMTP delivery. No automatic customer messages were added or sent during UAT. Print/PDF is generated by the browser from a company-guarded invoice page.
- Profile/banking/logo/default settings are company-specific. Logos are validated as PNG/JPEG/WebP under 2 MB and served behind billing access. Unsafe image payloads are rejected. View-only users can read/preview but cannot save invoices, customers, payments, profiles or settings. Write controls are hidden/disabled and the server separately rejects writes.

### Full-system seeded browser acceptance

A separate local database copy was seeded with **system-uat-alpha** and **system-uat-bravo**, each with customers, 30 products/services, stock locations/movements, suppliers, orders, invoices, contacts and employees. A chart of accounts and opening UAT cash balance supported transaction checks. Synthetic UAT users were verified only in that isolated database; live registrations were not bypassed. External email delivery was disabled. No original Invoice database, credentials or live business records were imported.

Fifteen functional/layout UAT groups plus the 20-page sweep passed (16 browser groups in total):

1. Original Invoice eight-page frontend/sidebar and seeded dashboard.
2. Customer creation through the UI, visible as the same CRM customer.
3. Draft → issue → partial/full payment → paid, reload persistence, preview/print/PDF.
4. Balanced invoice/discount accounting, overpayment and paid cancellation rejection.
5. Foreign company customer/invoice/print denial and ignored company-query manipulation.
6. General Staff denial for Expenses, expense APIs, Invoicing and Payroll without grants.
7. Invoice View-only reads with hidden create controls and rejected direct writes.
8. Product/location/stock receipt, confirmed sale, invoice generation and fulfilment; Sales invoice visible in the new app.
9. Purchase order approval, goods receipt and supplier bill posting.
10. Authorised expense submit/approve/pay with staff still denied.
11. Payroll employee/pay run creation, approval and paid transition with ledger hooks.
12. Private document library/document metadata persistence.
13. Shared project/checklist creation and assigned employee completion persisted.
14. Granted staff campaign creation through Marketing UI.
15. Mobile Invoice layout at 390px with no horizontal document overflow.

All **20 main tool pages** also opened successfully with seeded company data and were captured. No uncaught browser errors or HTTP 5xx responses were observed in the successful final run. These checks include actual UI actions for Invoicing and Marketing and authenticated browser API transactions for the cross-tool workflows; they do not claim every button in every app was exercised manually. Invoice Email/WhatsApp and paid-channel delivery actions were not triggered.

Artifacts: `docs/uat/invoicing-system-2026-11-17/` contains the full report, 30 workflow/tool screenshots, the generated sample invoice PDF, browser results and automated logs. The standalone full-system seed script/database is private under `.company-backups/system-uat/`; it is not production seed data or a second running live tenant deployment.

### Remaining production items

- Deploy to the remote server and repeat acceptance using its actual public origin, database, private media routing and configured SMTP/providers. Local browser UAT is not deployment sign-off.
- Load/concurrency testing, a backup restore drill, monitoring, scheduled delivery/retry workers, inbox/bounce tracking, HTTPS and remaining operational items above still apply.
- Source invoice sharing composes email/WhatsApp messages; SMTP invoice delivery and automatic PDF attachment are not implemented here. Do not present "issued" as provider delivery confirmation.
- Historic legal/customer/profile snapshots, credit notes/refunds for already-paid invoices, multi-currency consolidation/FX conversion and tax-policy review remain separate requirements. Issued monetary amounts are protected; current customer/business contact details are used in print views.
- New non-admin financial access must be granted deliberately per tool. Explicit Expenses Manage still does not create management approval authority. Payroll remains independently controlled.

Final validation: **357 application tests passed**, **11 focused Invoice tests passed with normal password hashing**, and all **16 seeded browser acceptance groups** passed (including the 20-tool page sweep). No uncaught browser errors or HTTP 5xx responses were observed in the successful run. Django checks, migration consistency, JavaScript syntax and whitespace checks passed. The full-suite fast hasher is confined to its test process; runtime password hashing is unchanged. Report: `docs/uat/invoicing-system-2026-11-17/system-report.html`. The actual local application was restarted with these final changes; remote deployment remains outstanding.


## Mentor sign-in without company codes — 17 November 2026

Implemented and checked locally:
- `/accounts/mentors/register/` collects email, password, name, expertise, optional practice/industry information and biography. Mentors do not choose a company code or username. Internal ownership identifiers are generated on the server; a submitted company code cannot attach a mentor to a business.
- `/accounts/mentors/login/` accepts mentor email and password. The business login includes a Mentor sign in link. Business/employee company-code login is unchanged.
- Email verification, resend, successful-verification instructions, approval emails and mentor password recovery no longer require or advertise an internal company code. Verification remains mandatory for app access. Directory approval and visibility remain separate, and the approved directory remains shared across companies.
- Mentor email uniqueness is checked across companies and protected by a normalized, case-insensitive database identity constraint. Profile email changes revoke verification/session access. A business account sharing a mentor's address does not become that mentor or receive its password reset.
- Existing mentor accounts retain their credentials and approval state. Migration backfills unique emails; ambiguous legacy mentor addresses are refused by email-only login/recovery until an operator corrects them. Local audit: two profiles, two identity records, zero duplicate-email groups and zero missing addresses.
- Rate limiting, CSRF, inactive-account/company restrictions and private ownership remain enforced. Password recovery never counts as email verification.

Validation: 30 focused tests passed with the normal password hasher; the full 371-test regression suite passed with a process-only fast test hasher. Six browser workflow groups passed, with six screenshots and no browser script errors. System checks passed; no pending model changes. Backup saved before local migrations. Main local app restarted on 5051; isolated UAT on 5052. Evidence: `docs/uat/mentor-email-login-2026-11-17/report.html`.

Release guidance: deploy these code changes and apply the new migrations before restarting application workers. This local validation does not deploy the remote server. Correct any missing/duplicate legacy mentor email addresses before enabling email-only access there. Set the production PUBLIC_APP_URL for emailed links. Browser checks used local pending email/in-memory delivery, not live inbox delivery.

Still separate outstanding work from the preceding request: calendar-based mentor availability and strict bookable-slot scheduling; final validation of invoice PDF SMTP delivery and the requested live invoice test; expanded all-app button/form UAT. The mentor identity change does not establish that these items are complete.


## Mentor calendar and shared bookable slots — 17 November 2026

Completed locally (supersedes the earlier calendar outstanding item):
- Mentors open Academy → Mentorship → Manage my availability (`/academy/mentor-calendar/`). Calendar day/month controls and a date/time form publish individual 30/60/90/120 minute sessions in SAST. Dates must be in the future and within the next year. Only the signed-in mentor can publish or withdraw their slots; pending mentors can prepare a calendar while awaiting approval.
- Authenticated verified users from any active company can open an approved visible mentor's calendar and choose a published free slot. Past/withdrawn/reserved slots are excluded. Free-text availability has been removed from the booking UI and management editing; old notes are retained only for history.
- Booking creation requires a real published slot. Old clients supplying a requested time may book only if it exactly matches a currently available published slot. The server sets the learner, owning company and scheduled start/end. Mismatched mentors/times and arbitrary dates are rejected.
- Pending and accepted requests reserve the mentor globally. Mentor locking, a second availability check and a partial unique database constraint prevent double reservations. Stale second-browser submissions return an actionable error. Publishing overlapping availability is rejected; adjacent sessions are allowed.
- Mentor acceptance opens the existing private conversation. Learner cancellation and mentor decline release the slot for other companies. Reserved slots cannot be withdrawn. Withdrawing unused availability hides it globally without deleting booking history. Republish cannot change the duration of a start time that has booking history.
- Calendar and confirmation messages show SAST start/end times, including the end date for sessions crossing local midnight. Verification/active-company restrictions, participant-only booking/chat access and CSRF remain enforced. Legacy time-only bookings are retained and block overlapping new availability using a one-hour window; review any different previously agreed duration during release.

Validation: 42 focused tests passed using the normal password hasher; all 391 regression tests passed using a process-only fast test hasher. Eleven browser workflow groups passed with twelve screenshots and no browser script errors: mentor publishing, overlap rejection, shared calendar, request persistence, stale second-company conflict, mentor acceptance, private messages/isolation, cancellation and cross-company rebooking, decline/rebooking and withdrawal. Company query tampering and database duplicate-slot enforcement were also checked. Browser data and mail delivery were isolated on local port 5052; no external email was sent by this UAT.

Evidence: `docs/uat/mentor-calendar-2026-11-17/report.html`, `browser-results.json`, focused/full test logs and the twelve PNG screenshots. New migration: `academy.0009_mentoravailability_mentorshipbooking_slot_and_more`. A local database backup was saved before migration, and the main app (5051) and isolated UAT app (5052) were restarted. System checks pass, with no pending model migrations. Remote server deployment has not been performed.

Remaining scheduling enhancements: recurring weekly availability, external calendar sync, video-meeting provisioning and scheduled reminders. Multi-worker/load verification on the chosen production database remains a deployment check; the browser conflict test uses two already-open calendars. Earlier invoice SMTP/PDF live-test validation and broader all-app button/form UAT remain separate outstanding tasks.


## Fresh mentor onboarding and deployment confidence — 17 November 2026

A completely new synthetic mentor completed the real browser onboarding path on isolated port 5052: registration without company code/username, blocked unverified sign-in, generated email confirmation (GET did not verify; POST did; reused token rejected), verified sign-in, pending calendar preparation, platform approval, visibility, Alpha booking, mentor acceptance/private messages and a separate Bravo booking. Neither the account nor approval was imported or preset. Only the synthetic approval reviewer was a verified setup fixture.

Twelve browser acceptance groups passed with fourteen screenshots and no browser script errors. Company-admin and mentor self-approval attempts were denied; approved-but-hidden profiles stayed private; known-slot direct booking attempts failed while the mentor was hidden; participants could not read the other company's booking. Visibility was restored for hands-on demo use. Approval email was queued once despite visibility changes. The current run also passed 66 relevant automated tests with the normal password hasher. The previous full application regression remains 391 passed; it was not rerun for this documentation-only follow-up.

Demo verdict: the mentor workflow is ready for a controlled local demonstration using the tested accounts, screenshots and captured email. Public deployment is **not yet signed off**. Concrete findings from the current local production-settings audit:
1. `security.W009`: the configured application secret is weak. Replace SECRET_KEY privately with a unique strong value during release; plan for existing session/signature invalidation.
2. PUBLIC_APP_URL is empty in the current environment. Set the real public HTTPS origin before release so all generated email actions have a usable absolute destination.
3. SMTP backend, host, authentication and transport encryption settings are present, but this run used local captured mail and did not prove real SMTP acceptance/inbox delivery. Repeat fresh onboarding against the intended public origin and a real inbox.
4. The production profile enables HTTPS redirects and secure session/CSRF cookies. Verify the deployed TLS/proxy setup; do not call an HTTP-only public credential flow secure production. Remote code/migrations, app-server supervision, restore/retry/monitoring and database concurrency checks remain deployment work.

Evidence: `docs/uat/mentor-onboarding-2026-11-17/report.html`, `browser-results.json`, `focused-tests.txt`, `deployment-check.txt`, `deployment-settings-summary.json` and fourteen PNG screenshots. The configuration summary contains only flags and the database engine, not SMTP credentials or secret values. No real account credentials, main-database rows or deployment configuration were changed in this run. No external email was sent.


## 2 December 2026 - local SME Companion preparation

Administration now contains mentor invitations, atomic CSV import, delivery status,
resend with token replacement/cooldown, approval/publication and future-slot counts.
Platform Administration stays restricted to platform managers. Company owners keep
only their company controls. The separate Mentorship navigation item is hidden for
platform managers. Community participation/rendering is preserved; the Academy
Growth screen is removed.

The company team page has a contained responsive member/invitation layout.
Business Diagnostic now saves an 18-question, six-category versioned snapshot with
per-company/per-user ownership, unknown-answer coverage and idempotent request UUIDs.
The bot does not consume these snapshots until phase 2. Migration academy.0014 was
applied locally after an online SQLite backup; existing assessments are retained.

Verification: the full offline regression run completed 661 tests with two optional
browser tests skipped and no failures. A subsequent 95-test focused run passed.
An isolated real-browser workflow exercised invite/accept/register/verify/login,
admin approval, mentor availability, simultaneous conflicting booking requests
(one reservation), acceptance/private chat, diagnostic persistence and user scope,
and desktop/mobile team and Administration layouts. Test mail was captured locally.

Production settings and Compose configuration checks passed. The prepared stack
has isolated PostgreSQL and Garage volumes, authenticated app media streaming,
separate AI/email workers, shared static/model-cache volumes and loopback ingress.
Private AI objects cannot use the legacy original-company media exception.

Runtime gates remain: actual Docker image build/start and Garage upload/download,
target PostgreSQL concurrency/load validation, public DNS/TLS, and real SMTP/inbox
acceptance. The local Docker engine was unavailable. A connection-only SMTP probe
returned OSError; no email was sent and credentials were not printed. Configuration
presence and captured test mail are not proof of external delivery. No remote
server or domain was changed. See docs/SME_Companion_Deployment.md for the release
procedure; deployment is deferred until workflow review is complete.
