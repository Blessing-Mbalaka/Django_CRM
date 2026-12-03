# Find SMEs integration report

Completed 25 November 2026.

## Delivered

The supplied `sme-explorer.zip` is integrated into the existing SME application as **Find SMEs**, accessible from Business Tools and the CRM navigation. The Flask application’s functions were ported into native Django endpoints so the tool uses the existing authentication, permissions, database and deployment. No second Flask server is needed.

The map interface, Esri basemap, service colours, filters and navigation controls are retained. The tool uses the existing green application shell and its own sidebar, with **Find SMEs**, **My business registry entry**, and an admin-only CSV-import shortcut. Leaflet 1.9.4 and its licence are served locally rather than depending on the script CDN.

## Shared registry and ownership

| Action | Access and behaviour |
|---|---|
| Read map, search, filters and nearby results | Verified companies with Find SMEs view access read the same shared registry |
| Bulk CSV import | Platform administrators only: superusers or original-company admin/dean accounts, with tool write access |
| Register a business | An authorised company user captures GPS, supplies trading name, province, service and address, then publishes |
| Update a business entry | The endpoint resolves the signed-in company’s own registration; submitted target company/registry IDs are rejected |
| Other companies’ registrations | Searchable/readable, without becoming the reader’s editable entry |

Business ownership restricts updates, not registry visibility. Registration is immediately shared; no additional approval queue was added. Company-submitted GPS is labelled as submitted information, not independent verification of location or SME status. Browser GPS requires HTTPS or localhost and the user’s location permission. Only the deliberately published business position is stored; live navigation does not continuously update the registry.

## Data and database

- Physical database table: `find_smes_businesslisting`.
- The active supplied CSV is `data/sa_smes_w_address.csv`, containing **19,064 rows**. The older 4,996-row CSV copies in the archive were not used.
- **19,064 records imported; zero rejected.** Re-running the seed command added zero rows and retained 19,064 records.
- Runtime reads and writes use database rows; uploads no longer rewrite CSV files.
- Shared CSV records retain their supplied coordinates, addresses, precision, province and service data. Existing service inference and South Africa coordinate bounds are preserved.
- CSV import accepts both combined `coordinates` and legacy `latitude`/`longitude` formats, and deduplicates by name and rounded coordinates. Existing valid service labels are retained.
- Each company has one updatable self-registration. Entry type, company ownership, submitting user, reported GPS accuracy and timestamps are recorded separately from the map fields.
- Local migrations `0001_business_directory` and `0002_shared_business_registration` have been applied.

For a fresh deployment:

```powershell
python manage.py migrate
python manage.py seed_sme_directory
```

The preload CSV is retained as a reproducible seed source, not the runtime datastore.

## Functionality retained

- Map display, business/area text search, province/service multiselects, marker colours and popups.
- CSV template, classification, valid-coordinate checks and duplicate handling; bulk upload access follows the revised admin-only requirement.
- Nearby businesses ordered by distance, radius filtering and live-location tracking.
- Walking/driving modes, destination search, map-point destinations, route geometry and instructions, rerouting and arrival behaviour.
- Nearby alerts, optional voice guidance and mobile controls.
- AfriGIS status, name/registration search, nearby company summaries, address enrichment and live-result CSV export.
- OpenRouteService routing when configured; the original Valhalla fallback and Nominatim address search remain.

Provider credentials supplied with the source were saved encrypted for the original company without exposing values in browser code or reports. Other companies do not inherit that company’s private credentials. AfriGIS/ORS service access and quota remain controlled by the provider account.

## Verification

| Check | Outcome |
|---|---|
| Focused Find SMEs suite | **12 tests passed** |
| Regression suite: finder, accounts, core, AI, companies and academy | **366 tests passed** |
| Desktop browser | All 19,064 businesses loaded, sidebar present, company-user CSV controls absent |
| Search | Searching Coffee returned 208 matching records in the live preloaded directory |
| Basemap | Actual Esri raster tiles loaded |
| GPS publication | Browser-captured test coordinates were posted through real CSRF-protected application requests |
| Shared discovery and ownership | Second company found the first company’s published test entry; its own editable registration remained separate |
| Mobile | Map and navigation verified at 390 px; data tools and filters collapse correctly |
| Browser errors | No JavaScript page errors in the completed run |
| Seed re-run | Zero additional records; 19,064 retained |
| Django checks / migration drift / JS syntax | Passed |

The browser used existing synthetic demo accounts and a clearly labelled temporary registration. That registration was removed after the checks. Real company business/financial records were not fabricated or changed. Test sessions did not print passwords or credentials. The browser test uses the execution environment’s configured proxy and ignores its test-network certificate errors; production browser TLS settings were not changed.

AfriGIS enrichment and external route/geocode response handling were tested with mocked provider responses. The Esri basemap was checked live. No claim is made that paid-provider credentials, quota or live routing availability were independently certified. External maps, routing and search still require service/network availability. The original map response limit remains 20,000 results; text/province/service searches narrow the shared pool before that limit.

Existing unrelated pagination-order warnings appeared in the broader suite; there were no failing tests in the final run.

## Evidence

- `docs/uat/find-smes-tests.txt`
- `docs/uat/find-smes-regression-tests.txt`
- `docs/uat/find-smes-browser.txt`
- `docs/uat/find-smes/desktop.png`
- `docs/uat/find-smes/mobile.png`
- `docs/uat/find-smes/gps-registration.png`

## Use it

Refresh **Business Tools → Find SMEs**. Companies can browse the shared registry and use **My business registry entry → Use my current GPS location → Publish my business**. Platform administrators can use **Import registry CSV** to grow the shared dataset in bulk.
