# CRM refinements release

## Recover a rejected push containing virtual environments

If GitHub rejects `.demo-venv` binaries, run from the CRM PowerShell terminal:

```powershell
python deploy/repair_large_file_push.py --apply --push
```

This removes `.demo-venv` and `312venv` only from unpushed commits, preserves the
application changes and detailed commit messages, and keeps installed environments
on disk. A local backup branch retains the original commits. The script commits
the ignore/repair changes and pushes only `main` without force. Do not push the
backup branch. Running the command without flags previews its checks.

This release separates platform content management from company ownership,
isolates company events, adds Administration/account navigation and improves
password reset and transactional email delivery.

## Commit and push from Windows PowerShell

Run in the CRM workspace from a terminal that can write to `.git`:

```powershell
& .\deploy\commit_refinements.ps1
```

The script runs focused tests and creates three detailed commits as
`Blessing-Mbalaka <bjmbalaka@gmail.com>`, then pushes `main` without force.
It stages only the listed release files. `-PlanOnly` previews the commit bodies
and file counts without committing or pushing. A rejected push stops the script;
resolve branch divergence before trying again.

## Redeploy on the VPS

After the push succeeds, run:

```sh
cd /opt/sme-companion
git pull --ff-only origin main
EXPECTED_COMMIT=$(git rev-parse HEAD) sh deploy/redeploy_refinements.sh
```

The redeployment script refuses tracked local edits and validates a PostgreSQL
backup before invoking the existing build/release/start workflow. Backups remain
under the ignored `deploy/private/backups` directory.

The release service applies `accounts.0012` (Company Owner labels) and
`academy.0015` (company-owned events and unique event slugs per company).
Legacy events stay with the original company, ID 1. Other companies see only
their own events; superusers use their own company's event calendar too.

In the VPS environment configuration, confirm `PUBLIC_APP_URL` is
`https://tdfsd.co.za`, `EMAIL_DELIVERY_ASYNC=True`, and the `email-worker` is
running. `EMAIL_WORKER_POLL_SECONDS` defaults to 5 and may be configured explicitly.
The Windows production environment file is ignored by Git and is not pushed.

## Verify after deployment

The script checks applied migrations, email queue/branding diagnostics, SMTP
connectivity/authentication without sending a message, and the public HTTPS
health endpoint. SMTP acceptance and actual inbox delivery are separate checks.

Request one password reset for an existing account, confirm the message arrives,
check its registered-company branding and public domain, and complete the reset.
Repeat with one fresh employee invitation if initial-password creation needs a
live check. Do not resend old queued sample emails to validate production.

If email says Test Company, inspect the company attached to that account and
the diagnostics' company names. Email templates use the registered company;
changing templates will not repair incorrect account-company membership or
previously rendered queued messages. No production company records were renamed
in this release.

If a check fails, stop and inspect the error. Do not automatically restore the
database or reverse the company-event migration, which could discard new data.
