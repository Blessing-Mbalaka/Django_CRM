# Mentor matching integration

Open `/academy/mentors/` from the academy's Mentorship navigation.

## Workflow

1. SME registration captures industry, years of operation, mentoring interests, city/area and optional coordinates. Existing SMEs can update these on the SME matching profile page.
2. Platform administrators can add a mentor with a biography and matching fields, or upload a UTF-8 CSV. Each invited mentor receives accept/reject links. Opening a link only displays a confirmation form; a CSRF-protected POST records the decision.
3. After acceptance, the mentor registration page is prefilled and the invited email is locked. The mentor chooses their own password, verifies their email, and submits their profile. Existing mentor registrations remain supported.
4. A platform administrator approves and publishes the profile. Only approved, published, available mentors with verified, active accounts in active workspaces are eligible for recommendations.
5. SMEs can approach several mentors; administrators can suggest mentors on behalf of a selected SME. A mentor accepts or rejects each approach through the mentor page or a signed email link.
6. Acceptance gives the approach the `approved` status. The SME administrator selects one approved mentor to confirm the assignment.
7. Assignment closes other pending/approved approaches for the SME and for the selected mentor. Both sides of every affected approach receive a queued email. Database constraints enforce one assigned mentor per SME and one assigned SME per mentor, including concurrent attempts.

Calendar session bookings and conversations remain accessible separately from the ongoing mentorship assignment.

## Source algorithm

The implementation follows `recommender/recommendation_engine.py` from the supplied Mentor Recommendation System:

- Normalise case and whitespace.
- Empty values, including legacy `none`/`null` strings, score zero.
- Identical nonempty text scores one.
- Other text uses `all-MiniLM-L6-v2` embeddings and cosine similarity clamped to [0, 1].
- Industry mentors compare their industry sector with the SME industry; academic mentors compare their academic discipline.
- Technical expertise is compared with the SME's mentoring interests.
- Location similarity is exact normalised city/area equality.
- Default score: `100 × (0.40 × sector + 0.40 × expertise + 0.20 × location)`, rounded to two decimals.
- Rank each mentor category and retain up to three per category, with mentor ID breaking equal scores. Assignments are explicitly confirmed instead of following the source's automatic two-mentor assignment.

Legacy CRM profiles fall back from industry sector to `industries` and from technical expertise to `expertise`. Authorised backend administrators can adjust the three weights in Django administration under Academy → Mentor matching weights (`/admin/academy/mentormatchingweights/`); values must be between zero and one and total one. The company-facing page does not expose weight forms, component explanations or numeric scores. Posting weight changes to the mentor page is forbidden, including for platform managers.

Recommendations appear as patterned mentor tiles with accessible details dialogs. The dialogs show biography, expertise, industry/discipline and experience; Escape, the close button and the backdrop dismiss them. Existing approach, acceptance and assignment workflows are preserved.

GPS distance uses the Haversine formula, separately from the original score. A radius filter excludes profiles with missing coordinates; without that filter they remain eligible with distance shown as unknown. Nearest-first sorts the shortlisted recommendations. Distances are straight-line kilometres, not travel distances.

## Data and location

Missing years and coordinates are stored as database NULL; optional text is an empty string. Signup and matching profile forms validate coordinate pairs and geographic ranges. GPS uses browser permission, with a clickable/draggable Leaflet pin, manual coordinate entry, and a clear option. HTTPS or localhost is required for browser GPS.

CSV columns:

```csv
name,email,biography,mentor_type,industry_sector,academic_discipline,experience,years_of_experience,technical_expertise,location,latitude,longitude
```

Only `name,email` are mandatory. `mentor_type` is `industry` or `academic` and defaults to industry. The importer validates all rows before queuing invitations, limits uploads to 2 MB / 500 rows, and rejects duplicate emails and existing mentor accounts. Invitations expire after 14 days.

## Setup and notifications

```powershell
python -m pip install -r requirements-rag.txt
python manage.py setup_mentor_matching
python manage.py migrate
```

The web process loads the cached model locally without downloading it during a recommendation request. If it is unavailable, the page explains that recommendations are unavailable and still offers profile browsing and existing approaches.

Notifications reuse the existing `EmailNotification` outbox and company SMTP delivery. Configure `PUBLIC_APP_URL`, SMTP settings and `TRANSACTIONAL_EMAILS_ENABLED`. Pending/failed messages use the existing retry command:

```powershell
python manage.py send_pending_notifications --company YOUR_COMPANY_CODE
```

Invitation and approach emails contain both accept and reject buttons. Signed approach links expire after 14 days. Decision links are replay-safe and cannot assign a mentor by GET.

## Validation

```powershell
python manage.py test apps.academy apps.accounts apps.companies --noinput
python manage.py check
python manage.py makemigrations --check --dry-run
```

Focused tests in `apps/academy/tests/test_matching.py` cover source scoring, embeddings/cosine, nullable signup data, coordinate validation, profile persistence, proximity, category ranking, weight editing, permissions, tenant isolation, signed links, invitation onboarding, atomic CSV validation, database assignment constraints and notification fan-out. Emails in tests use Django's local-memory backend.

For browser GPS/pin checks, run a local server on port 8129, then:

```powershell
python tests/browser/test_mentor_matching.py
```

The browser test uses synthetic GPS coordinates and submits no registrations.

For recommendation dialogs, funding tiles and the optional tender table, render
isolated synthetic pages and run the Node browser harness:

```powershell
$env:SME_RECOMMENDATION_BROWSER_TEST = '1'
python manage.py test apps.academy.tests.test_recommendation_browser --noinput
node tests/browser/test_recommendation_tiles.cjs
```

Desktop defaults to the table and mobile (620 px and below) defaults to tiles.
Both layouts offer the view toggle; an explicit selection overrides the default.
The table retains the same publication/status/search filters as the tiles.
Switching views preserves filters and resets the page; pagination retains the
selected view. Missing dates and submission details direct users to the original
notice. Imported source references are labelled as such rather than presented as
official tender numbers.

Funding and tenders show a New badge until the current user opens their detail
page, expands their requirements/table details, or opens the original notice.
Viewing the directory or opening the header bell does not mark listings viewed.
Receipts persist per user across sessions; colleagues retain their own unread
state. Repeat imports update the existing listing without resetting its receipt.
The header bell counts published, nonexpired, nonwithdrawn unseen listings and
links to individual details or the New-only directory. Apply migration
`academy.0013_funding_opportunity_views` before serving the updated application.
