# Public funding and tender directory

The existing global `FundingOpportunity` catalogue now supports `/academy/funding/`, a responsive card directory linked from the academy Funding navigation. Existing administrator listings and CSV imports are retained in the same database table.

Filters are shared by the directory and `/api/v1/academy/funding/`: `q`, `country`, `type`, `audience`, `source`, `category` and `status`. Country identifies the opportunity/project location, not applicant nationality eligibility. Audience tags support discovery; applicants must check the source's actual rules. Grants.gov tags use its official applicant eligibility codes rather than matching phrases such as “other than institutions of higher education”.

## Sources

| Source key | Publisher | Integration |
| --- | --- | --- |
| etenders | SA National Treasury | Public OCDS Release API, with required release-date range and pagination |
| grants_gov | Grants.gov | Public search2 and fetchOpportunity APIs; currently posted opportunities |
| ukri | UK Research and Innovation | Public RSS, with opportunity-page status, type and date extraction when available |
| nrf | National Research Foundation | Public WordPress API; researcher, student and related open-call categories |
| world_bank | World Bank | Public procurement API; invitations for bids, excluding awards |
| ted | EU Tenders Electronic Daily | Public Search API; standard contract notices within the requested publication-date range |
| sa_programmes | NYDA, SEDFA, TIA | Official programme guides with unknown application status until checked at source |

Official references:

- [National Treasury transparency portal](https://data.etenders.gov.za/)
- [eTenders OpenAPI](https://ocds-api.etenders.gov.za/swagger/v1/swagger.json)
- [Grants.gov Search2](https://www.grants.gov/api/common/search2)
- [Grants.gov opportunity details](https://grants.gov/api/common/fetchopportunity)
- [UKRI funding finder](https://www.ukri.org/opportunity/)
- [NRF funding](https://www.nrf.ac.za/funding/)
- [TED Search API](https://docs.ted.europa.eu/api/latest/search.html)
- [World Bank procurement](https://projects.worldbank.org/en/projects-operations/procurement)

The programme guides distinguish grants from repayable finance: NYDA's grant programme, SEDFA financial support, SEDFA Youth Challenge Fund and TIA funding solutions. Programme guides are not asserted to be currently open grant calls.

## Importing

Platform administrators can refresh one source page or import a CSV from the Funding page. For larger imports:

```powershell
python manage.py sync_funding --source all --pages 1 --page-size 25 --days 30
python manage.py sync_funding --source etenders --pages 10 --page-size 100 --days 30
```

Limits: 1–100 pages, 1–100 requested records per page, and a 1–366 day publication lookback where the source supports it. These are bounded imports and do not represent complete global coverage. UKRI uses its own feed page size. World Bank currently imports invitations for bids; other procurement stages are excluded. Admin refresh is explicit; no unattended schedule is installed.

Records are updated by `(source_key, external_id)` with stable slugs and preserved administrator publication decisions. Older source revisions cannot overwrite newer ones. A page is imported atomically. A failed later page retains earlier successful pages. Missing or closed opportunities are not inferred from their absence in a partial source refresh. `FundingSyncRun` records successes, partial runs, counts, failures and refresh times.

Application links open the official notice or programme guide, where applicants can find submission instructions. Some publishers require their own registration before applying. No applications are submitted by the importer.

Closing dates are nullable. Expired dates, explicit closures and withdrawals are excluded by default. Missing dates remain “check status at source”. RSS descriptions are stripped to plain text, and application/source URL schemes are validated. API keys are not required for these public discovery endpoints. Source APIs can time out or return server errors; failures retain previously imported records and are visible in source history.

CSV templates add `country,funding_type,audiences,source_url,source_status` to the original columns. Original 11-column CSVs remain accepted. Audience tags use pipe-separated `university|entrepreneur|sme|nonprofit|individual`. Imports are platform-admin-only.

## Validation

- `docs/uat/funding-mentor-focused-tests.txt`: 51 focused checks passed.
- `docs/uat/funding-mentor-regression-tests.txt`: 124 regression checks passed, including academy APIs, CSV imports, mentor matching, bookings, identity and verification.
- `docs/uat/funding-source-final-tests.txt`: 22 final source tests passed, including transport errors and page rollback.
- `docs/uat/mentor-funding-browser-checks.txt`: signup GPS/pins and desktop/mobile directory checks with synthetic GPS and in-process Django responses. External CDN assets and map tiles are excluded from this browser mode.
- `docs/uat/funding-live-import.txt`: latest live publisher import outcomes; failed-source messages are retained in database history too.

The accounting integration was inspected without changing its posting rules: issuing invoices, recording payments, approving expenses, posting supplier bills, fulfilling stock sales and approving payroll call the accounting posting services when canonical system accounts are configured. Existing inventory already has phone layouts and responsive navigation at `/inventory/`.

## Initial live import, 28 November 2026

The final batch refreshed ten records each from Grants.gov, UKRI, NRF, World Bank and TED, plus four official South African programme guides. Previously imported World Bank records were retained when later search results changed. eTenders returned HTTP 500 during the final batch; its failed run is visible on the source card and no tender records were fabricated. Programme guides link to NYDA, SEDFA and TIA; they are not labelled as confirmed open calls.

## eTenders documentation retry

The [official OpenAPI](https://ocds-api.etenders.gov.za/swagger/v1/swagger.json) defines `PageNumber`, `PageSize`, `dateFrom` and `dateTo` on `GET /api/OCDSReleases`, plus individual release retrieval by OCID. Live probes found that single-record requests succeeded while larger batches returned HTTP 500 for the same date range. The adapter now tries the requested batch and, on failure, retries its logical offsets as `PageSize=1` requests with at most five concurrent requests.

Fallback records are deduplicated by OCID, retaining the latest available source revision. Missing single-record pages are counted and reported as a partial import. A complete failure never appears as a successful zero-record import. Source records use the documented OCID endpoint for provenance and publisher-supplied tender document URLs for application instructions. The previously assumed `/Home/Details?id=...` route returned 404 and is no longer generated.

Probe and verification logs are under `docs/uat/etenders-*`. `scripts/test_funding_offline.py` runs the funding tests with Python socket connections disabled. `scripts/sync_etenders_checked.py` permits only anonymous Treasury API GET requests through the configured network route during live verification.
