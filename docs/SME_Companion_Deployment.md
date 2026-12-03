# SME Companion release preparation

Target origin:
`https://sme-companion.co.za`. The domain has not been purchased or changed by
these scripts, and no remote server has been modified.

## Permissions and onboarding

Ordinary company accounts do not receive platform Administration. Company owners
retain control of their own team and tools. Platform managers are restricted to
the original platform company. Removing navigation does not replace API checks.

Administration → Mentor applications offers Add mentor, CSV template/import,
invitation delivery status, replacement invitations, profile review, approval,
publication and future-slot counts. Mentors accept invitations, choose their own
passwords, verify their email and publish availability. Businesses request a slot;
mentor acceptance enables a private participant-only conversation. Approval does
not bypass email verification. CSV imports validate all rows before saving;
duplicate active invitations are blocked by the database. Replacement links
invalidate previous invitation tokens and are rate limited.

The community/forum renderer and participation rules are preserved. The Academy
Growth screen is removed. Business Diagnostic now saves a versioned 18-question,
six-category capability snapshot. Unknown answers reduce evidence coverage;
scores are an indicative self-assessment, not a validated benchmark, compliance
finding or funding decision. Stored text/answers, category scores, methodology,
stage, author and company are retained for phase 2. Bots do not consume them yet.
Each request UUID can save only one answer set for its user/company.

## Private settings

Run `python scripts/prepare_docker_env.py` once. It preserves an existing
`.env.production`, generates separate app/PostgreSQL/Garage secrets, retains any
existing integration encryption key and copies current SMTP settings without
printing credentials. Inspect the generated file privately. SMTP settings being
present does not demonstrate delivery. Confirm the sender and public domain.

Never commit `.env.production`. Preserve the encryption key across updates and
restores. Existing encrypted credentials cannot be recovered with a new key.

## Isolated container stack

The Compose project is `sme-companion`, with its own database, bucket and named
volumes. Existing server database containers are not touched. Only the web entry
point binds a host port: `127.0.0.1:8087` (configurable). PostgreSQL, Garage S3/RPC
and administration ports remain inside the app network. An existing database can
be integrated later using a dedicated database and role after server inspection.

On the target Linux host, after copying reviewed source and private settings:

```sh
docker compose --env-file .env.production -f compose.production.yaml config --quiet
LOCAL_AI=1 sh deploy/start.sh
```

The script serialises deployments, builds CPU inference dependencies, migrates,
collects shared static assets, checks production settings and caches MiniLM for
mentor recommendations. With `LOCAL_AI=1`, it also starts Ollama and explicitly
pulls TinyLlama before starting the AI worker. Initial image/model downloads need
network access and disk space. Subsequent runs preserve data and credentials.
No seed/demo accounts or database flush is run. Leave `LOCAL_AI` off only when
using another configured Ollama endpoint or accepting retrieved-evidence fallback.

Create the first operator with `docker compose --env-file .env.production -f
compose.production.yaml exec backend python manage.py createsuperuser`, then use
the existing email-verification command/flow to verify that account. The original
company is created by migration. Never publish the synthetic UAT accounts.

For the initial operator, request verification with:

```sh
docker compose --env-file .env.production -f compose.production.yaml exec backend \
  python manage.py request_email_verification --company original --username YOUR_OPERATOR
```

The email worker will deliver the link when SMTP is available. Confirm it in the
selected real inbox. `python manage.py check_smtp_connection` tests connection and
configured authentication without sending a message; it does not prove delivery.

Put the HTTPS reverse proxy in front of port 8087 after DNS and certificate
configuration. `deploy/host-nginx.conf.example` is for a host Nginx installation;
an existing container-based ingress needs the equivalent upstream/network rule.
The trusted proxy must overwrite X-Forwarded-Proto. Do not publish the internal
HTTP app directly: production uses secure cookies and HTTPS redirects.

`deploy/start.sh` checks listening TCP ports and Docker port bindings before
building. It reuses this app's existing loopback port on updates, or selects
the next free port from `APP_BIND_PORT` (default 8087). The selected upstream is
printed at startup and completion. Configure the HTTPS proxy with that actual
port. The check cannot reserve a port against another concurrent deployment;
Docker will refuse a collision rather than stop another service.

## Files, mail and background work

Company uploads and private AI source/queue files use the private Garage bucket.
Media URLs stay on the authenticated application route, where tenant, document
and tool permissions are checked before streaming. Garage is not a public media
website. Existing local uploads require an explicit copy/migration; they are not
silently imported by container startup.

Production queues transactional emails rather than waiting for SMTP in the web
request. The email worker delivers/retries the outbox, with an atomic delivery
claim and a three-attempt limit. “Sent” means SMTP acceptance, not inbox receipt.
SMTP cannot guarantee exactly-once inbox delivery when a connection fails after
the remote server accepts a message. Replaced invitation tokens become invalid.

### Mentor SMTP acceptance test

For a local Wi-Fi test, keep `scripts/run_lan_demo.py --address YOUR_WIFI_IP` running and use a second terminal:

```powershell
.\.demo-venv\Scripts\python.exe manage.py test_mentor_onboarding_email --to bjmbalaka@gmail.com --origin http://192.168.7.108:8000
```

Replace the IP if `ipconfig` shows a different Wi-Fi address. This checks the configured SMTP connection/authentication before creating an invitation, chooses an existing verified original-company platform administrator, and processes only the specified recipient's mentor invitation. It does not drain other queued notifications or create an approved mentor/password. An optional `--inviter USERNAME` selects the existing platform inviter explicitly. A successfully sent invitation is not sent again just by rerunning the command. Deliberate replacements use Administration → Resend.

Confirm actual receipt (including spam), then open the invitation in a private browser, accept, create the mentor profile/password, verify the second email, and sign in through Mentor sign in. Finally approve and enable directory visibility from platform Administration, publish a slot as the mentor, request it from the demo business, and accept it as the mentor. Confirm the private conversation is accessible only to those participants. Keep the local server running for the email links. Repeat with the final HTTPS origin before public cutover.

The AI worker is a separate serial process. Its database leases/retries are
preserved. Worker separation protects request capacity; CPU/RAM are still shared.
TinyLlama answer quality remains subject to retrieval and evidence limitations.

## Before public cutover

- Run the application suite against the target PostgreSQL database engine and
  perform the isolated browser workflow.
- Start the actual containers; verify health, a private upload/download and an
  AI source upload. Local configuration validation alone is not a container test.
- Send a fresh invitation and verification email to an explicitly selected real
  inbox; verify the public HTTPS links, booking request and mentor confirmation.
- Verify DNS, TLS and session/CSRF cookies at the public origin.
- Back up PostgreSQL plus Garage data/metadata and retain private settings and
  encryption keys. Test restoration before relying on the instance for real data.

Single-node Garage here is for the temporary deployment and provides no server
redundancy. Named volumes preserve container restarts but are not off-server
backups. Do not use `docker compose down -v` during updates.
