# Company email login and deployment checks

Updated 28 November 2026.

Users now sign in with email and password. New business registration generates a
unique internal company slug and owner username; neither is requested in the
signup form. Existing company IDs, slugs, users and passwords remain valid.
The database company foreign key continues to define ownership.

When several accounts match the same email and password, the user chooses a
company after password validation. Accounts with a different password are not
offered. The server-side selection expires after five minutes. Password changes,
email verification revocation, account deactivation and company deactivation
invalidate the applicable choice. CSRF protection applies to selection. A new
login attempt clears the previous pending selection. Passwords are never stored
in the selection session.

Password recovery and verification resend require email only. Recovery sends a
separate company-branded link for each eligible account at that address. The user
ID and token determine the recovery account; a company query parameter cannot
change it. Recovery does not verify an unverified email. Existing emailed reset
links remain compatible. Invitation and account emails no longer instruct users
to enter company codes. Legacy integrations can still POST a company code and
username to login; normal users do not see those fields.

## Verification status

- Browser checks passed for email login, password reset, verification, company
  selection and signup on desktop and mobile. GPS capture, pin placement,
  coordinate clearing and directory layouts passed. External map imagery was
  excluded from this browser run.
- Calendar regression passed: all 55 events, year and category filters, paging,
  search, cross-year events and mobile layout.
- Map regression passed with mocked tiles, including denied location permission
  and blocked tiles. Live imagery remains unverified in this environment.
- Database migration plan is current. `makemigrations --check --dry-run` reports
  no changes. Python syntax checks and `git diff --check` passed.
- The initial focused login run executed 17 tests: 15 passed and two exposed the
  same missing-query-parameter template error. That error was corrected, and the
  rendered login page subsequently passed the browser checks. The test module
  now contains 18 tests; its complete rerun is still required.
- Full regression runs were blocked by automatic approval review due to an
  unexpected connection to a Visual Studio telemetry endpoint with an unknown
  payload. The user approved disabling telemetry, not transmitting that payload.
  The persistent Windows opt-out could not be written because registry access
  and sandbox elevation are restricted. The process-only opt-out did not resolve
  the block. There is no verified full-suite pass for this revision.

## Remaining deployment gates

The local production configuration check reports:

| Check | Result |
|---|---|
| Strong production SECRET_KEY | Action required: Django security.W009 |
| Public HTTPS PUBLIC_APP_URL | Action required |
| Public ALLOWED_HOSTS configured | Pass |
| SMTP backend, host and sender configured | Pass; live delivery not exercised |
| DEBUG disabled and secure session cookies | Pass |
| Transactional notifications enabled | Pass |
| Database migrations applied | Pass |
| Local database engine | SQLite |

Replace SECRET_KEY with a securely generated production value on the deployment
server. Set PUBLIC_APP_URL to the actual HTTPS origin and configure ALLOWED_HOSTS
for that domain. Do not publish the development .env file. Existing sessions and
outstanding signed tokens may be invalidated when changing SECRET_KEY.

The destination server, domain, database capacity, TLS proxy, static/media serving
and worker services still need confirmation and verification on that server.
No remote deployment was performed. The current database configuration uses
SQLite; this check does not establish capacity for the intended production load.

## Commands to finish validation

Run from the repository root in a local terminal:

```powershell
.\.demo-venv\Scripts\python.exe scripts\test_system_offline.py
.\.demo-venv\Scripts\python.exe scripts\check_deployment.py
.\.demo-venv\Scripts\python.exe manage.py makemigrations --check --dry-run --no-input
.\.demo-venv\Scripts\python.exe tests\browser\test_mentor_matching.py
node tests/browser/test_calendar_years.cjs
node tests/browser/test_matching_map.cjs
```

The system test runner blocks Python outbound socket connections and uses
in-memory email. It uses fast test password hashing; production password hashing
is unchanged. It discovers tests under apps and functionalities. It does not
exercise live SMTP, API providers, a production reverse proxy or production load.
The deployment checker prints configuration status without secret values and
returns nonzero while deployment gates remain open.

Before release, back up the destination database and media, install the project
dependencies, run migrations and collectstatic using production settings, and
configure the Django WSGI server behind HTTPS. Run `run_ai_worker` as a supervised
worker and schedule `send_pending_notifications` and the chosen `sync_funding`
sources. Review queued notifications before enabling live delivery. Cache the
mentor matching model using `setup_mentor_matching` on the deployment host.
Verify login, recovery, one invitation, tenant isolation, accounting posting,
inventory, calendar and funding on staging before switching public traffic.
