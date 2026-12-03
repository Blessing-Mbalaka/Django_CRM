# SME system: dummy companies, users and test data

Current local test-data guide, checked on **17 November 2026**. Counts below are the earlier inventory snapshot; the later fresh-onboarding test added a reviewer, mentor, two slots, two bookings and messages as described below. Counts change when you test.

## Open the test app

- **Company sign-in:** http://127.0.0.1:5052/accounts/login/
- **Mentor sign-in:** http://127.0.0.1:5052/accounts/mentors/login/
- **Academy:** http://127.0.0.1:5052/academy/
- **Mentor calendar:** http://127.0.0.1:5052/academy/mentor-calendar/
- **Invoicing:** http://127.0.0.1:5052/billing/
- **Marketing:** http://127.0.0.1:5052/growth/
- **Project management:** http://127.0.0.1:5052/tasks/
- **Inventory:** http://127.0.0.1:5052/inventory/
- **Company team and tool access:** http://127.0.0.1:5052/accounts/team/

Use **5052** for these dummy logins. The main local app uses **5051** and a different database. These credentials do not establish access to the deployed website.

## Dummy companies

| Company | Company code | Purpose |
| --- | --- | --- |
| UAT Alpha Trading | `system-uat-alpha` | Main business workflow and permission tests; includes extra transactions created during browser testing. |
| UAT Bravo Consulting | `system-uat-bravo` | Second business for isolation checks and cross-company mentor bookings. |
| UAT Mentor Practice | No code needed for mentor sign-in | Owns the Nandi Calendar test mentor account; the approved mentor serves users from both businesses. |

The same username can exist in Alpha and Bravo. The company code chooses the business at sign-in; subsequent access follows the authenticated account. Changing a company value in a URL must not expose another business's private records.

## Dummy company users

### Copy these sign-in details

Company sign-in: http://127.0.0.1:5052/accounts/login/

| Company | Company code | Username | Password |
| --- | --- | --- | --- |
| Alpha | `system-uat-alpha` | `uat.admin` | `System-UAT-Password-947!` |
| Alpha | `system-uat-alpha` | `uat.staff` | `System-UAT-Password-947!` |
| Alpha | `system-uat-alpha` | `uat.worker` | `System-UAT-Password-947!` |
| Alpha | `system-uat-alpha` | `uat.peer` | `System-UAT-Password-947!` |
| Alpha | `system-uat-alpha` | `uat.viewer` | `System-UAT-Password-947!` |
| Bravo | `system-uat-bravo` | `uat.admin` | `System-UAT-Password-947!` |
| Bravo | `system-uat-bravo` | `uat.staff` | `System-UAT-Password-947!` |
| Bravo | `system-uat-bravo` | `uat.worker` | `System-UAT-Password-947!` |
| Bravo | `system-uat-bravo` | `uat.peer` | `System-UAT-Password-947!` |
| Bravo | `system-uat-bravo` | `uat.viewer` | `System-UAT-Password-947!` |


**Password for every `uat.*` account below: `System-UAT-Password-947!`**

Each username exists in **both** companies. Enter either company code from the table above. All ten accounts were checked as active, verified and matching this password.

| Username | Company role | What to test |
| --- | --- | --- |
| `uat.admin` | Administrator | Team invitations, per-user tool grants, company transactions, accounting and payroll. This is a company administrator, not a platform superadmin. |
| `uat.staff` | General Staff | Academy and mentor bookings; ordinary staff restrictions. Marketing is View. Financial tools, expenses, invoicing and payroll are denied. |
| `uat.worker` | General Staff with tool grants | Marketing Manage and Project Management Manage; financial and payroll access remains denied. |
| `uat.peer` | General Staff | Collaboration and project/task ownership restrictions; ordinary staff financial restrictions. |
| `uat.viewer` | General Staff with an invoicing grant | Invoicing View: inspect invoices while create/edit/payment controls remain restricted. Payroll is denied. |

General staff have Manage access to Tasks and Documents by default, subject to their existing project/document ownership rules. A tool grant does not bypass record ownership. Invoicing View for `uat.viewer` does not make every other tool View-only.

Additional `demo.*` accounts appear as owners of seeded records. Use the verified `uat.*` accounts above for sign-in; the old shared demo-password login is deliberately rejected.

## Platform reviewer for mentor approval (local test site only)

This additional test account can approve mentors through **Academy → Manage → Mentor applications**. Ordinary Alpha/Bravo company administrators cannot approve global mentors.

| Company code | Username | Password | Sign-in |
| --- | --- | --- | --- |
| `original` | `uat.onboarding.reviewer` | `Onboarding-Reviewer-UAT-947!` | http://127.0.0.1:5052/accounts/login/ |

This is a privileged synthetic account in the isolated test database, not a production platform credential.

## Dummy mentor user

| Field | Value |
| --- | --- |
| Display name | Nandi Calendar |
| Email | `calendar.mentor@example.test` |
| Password | `Mentor-Calendar-UAT-947!` |
| Company code | Not required |
| State | Active, email verified, approved and visible |

Open **Mentorship → Manage my availability** to publish a date, SAST start time and session length. Publish an unused future time for a fresh test. Session lengths are 30, 60, 90 or 120 minutes.

Open the mentor and company accounts in separate browsers or private windows. `.test` email addresses are synthetic. The isolated test server uses local in-memory mail and does not send these test notifications to real inboxes.

### Existing mentor slots

All times are **SAST (UTC+2)**. This is the state when the README was written; your bookings will change it. Past dates disappear from users' available calendars automatically.

| Date | Time | State |
| --- | --- | --- |
| 2026-11-24 | 10:00–11:00 | Reserved |
| 2026-11-24 | 11:00–12:00 | Available |
| 2026-11-24 | 13:00–14:00 | Available |
| 2026-11-25 | 10:00–11:00 | Available |
| 2026-11-25 | 11:00–12:00 | Available |
| 2026-11-25 | 13:00–14:00 | Available |
| 2026-11-26 | 10:00–11:00 | Reserved |
| 2026-11-26 | 11:00–12:00 | Available |
| 2026-11-26 | 13:00–14:00 | Withdrawn |

## Fresh mentor onboarding demo (tested end to end)

A second mentor was created through the registration form, verified through its generated email link and approved using the platform management UI. Its details are:

| Field | Value |
| --- | --- |
| Mentor name | Onboarding Mentor 1794947945341 |
| Mentor email | `fresh.mentor.1794947945341@example.test` |
| Password | `Fresh-Mentor-Onboarding-947!` |
| Company code | None: use http://127.0.0.1:5052/accounts/mentors/login/ |
| Date used in the test | 2026-12-01 (SAST) |
| Current demo state | Approved and visible; first Alpha booking accepted with messages, second Bravo booking pending |

For a new manual booking demonstration, publish another unused slot. The test site's mail is captured locally, so a new signup to a `.test` address will not receive an external inbox email. The documented mentor is already verified for hands-on use. See the [fresh onboarding screenshots and deployment verdict](docs/uat/mentor-onboarding-2026-11-17/report.html).

## Current business data

Both businesses contain a starting trading dataset: customers, mining suppliers, products/services, stock history, a purchase/receipt/bill/payment chain, a sales/delivery/invoice/payment chain, expenses, engagements and tasks. Alpha also includes additional records created by browser workflow testing.

| Records | Alpha | Bravo |
| --- | ---: | ---: |
| Customers | 7 | 5 |
| Suppliers | 10 | 8 |
| Products and services | 32 | 30 |
| Stock locations | 3 | 1 |
| Stock movements | 121 | 116 |
| Purchase orders | 3 | 1 |
| Goods receipts | 2 | 1 |
| Supplier bills | 2 | 1 |
| Supplier payments | 1 | 1 |
| Sales orders | 3 | 1 |
| Deliveries | 3 | 1 |
| Invoices | 6 | 2 |
| Customer payments | 7 | 1 |
| Expenses | 2 | 1 |
| Ledger accounts | 14 | 13 |
| Journal entries | 19 | 1 |
| Engagements | 4 | 4 |
| Project boards | 2 | 1 |
| Tasks | 3 | 1 |
| Projects | 1 | 0 |
| Marketing contacts | 5 | 5 |
| Marketing leads | 1 | 1 |
| Marketing campaigns | 1 | 0 |
| Payroll employees | 1 | 0 |
| Pay runs | 1 | 0 |
| Payslips | 1 | 0 |
| Documents | 1 | 0 |
| Mentorship bookings | 4 | 1 |
| Private conversations | 3 | 0 |

Both businesses have a synthetic posted opening bank journal of **ZAR 100,000**, reference `UAT-OPENING`. This is an opening entry, not the current bank balance after subsequent activity.

Sample customers include **Demo · Mzansi Fresh Foods**, **Demo · Ikhaya Community Trust**, **Demo · Tshwane Digital Works** and **Demo · Vela Manufacturing**. Sample suppliers include **Demo · Mponeng Mining Supplies** and **Demo · Highveld Industrial Equipment**. The catalogue includes PPE, drilling supplies, pumps, ventilation parts and maintenance/training services.

### Named transactions to find

All amounts below are **ZAR**. Purchase-order total is the line/cost total before the supplier bill's VAT; the bill carries its tax-inclusive amount. Payment rows show the payment amount rather than an invoice total.

| Company | Transaction | Reference | State | Total / amount | Paid | Balance |
| --- | --- | --- | --- | ---: | ---: | ---: |
| Alpha | Customer invoice | `DEMO-INV-0001` | Part Paid | 89700.00 | 10000 | 79700.00 |
| Alpha | Purchase order | `DEMO-PO-0001` | Received | 1212940.00 | — | — |
| Alpha | Sales order | `DEMO-SO-0001` | Fulfilled | 89700.00 | — | — |
| Alpha | Supplier bill | `DEMO-CCS-1042` | Part Paid | 1394881.00 | 50000 | 1344881.00 |
| Alpha | Payment | `DEMO-EFT-INV-0001` | Recorded | 10000.00 | — | — |
| Alpha | Supplier Payment | `DEMO-EFT-PO-0001` | Recorded | 50000.00 | — | — |
| Bravo | Customer invoice | `BRAVO-SECRET-INVOICE` | Draft | 575.00 | 0.00 | 575.00 |
| Bravo | Customer invoice | `DEMO-INV-0001` | Part Paid | 89700.00 | 10000 | 79700.00 |
| Bravo | Purchase order | `DEMO-PO-0001` | Received | 1212940.00 | — | — |
| Bravo | Sales order | `DEMO-SO-0001` | Fulfilled | 89700.00 | — | — |
| Bravo | Supplier bill | `DEMO-CCS-1042` | Part Paid | 1394881.00 | 50000 | 1344881.00 |
| Bravo | Payment | `DEMO-EFT-INV-0001` | Recorded | 10000.00 | — | — |
| Bravo | Supplier Payment | `DEMO-EFT-PO-0001` | Recorded | 50000.00 | — | — |

The same `DEMO` reference in Alpha and Bravo represents two separate company-owned records. `BRAVO-SECRET-INVOICE` is a dummy isolation marker: Bravo's administrator can see it; Alpha must not see it.

Some starting records are direct seed fixtures. Their displayed states and payments are useful for browsing, but do not prove complete historical ledger reconciliation. Create a new transaction through the UI to verify the posting workflow and its journals. Check amounts against the particular transaction; do not combine currencies or treat the opening balance as a reconciliation report.

## Shared academy content

The academy catalogue and approved mentor directory are shared. Learner progress, bookings, private conversations, event registrations and company discussions follow their own user/company permissions. Counts below are catalogue records, including unpublished records; the UI shows only eligible published content.

| Content | Records | Sample test content |
| --- | ---: | --- |
| LearningPath | 9 | UAT Business Basics |
| Course | 73 | UAT Cash Flow Essentials |
| CourseModule | 649 |  |
| AcademyResource | 2 | UAT Cash Flow Checklist |
| AcademyEvent | 2 | UAT Growth Workshop, UAT One-seat Clinic |
| FundingOpportunity | 1 | UAT Funding Readiness |
| Diagnostic | 2 | UAT Business Check |

`UAT Growth Workshop`, `UAT One-seat Clinic`, `UAT Cash Flow Essentials` and `UAT Business Check` provide specific examples to exercise. Event dates/capacity and publication state determine whether registration is currently available. The one-seat clinic can fill globally across businesses.

## Workflows to try

1. **Mentor availability and booking:** sign in as Nandi, publish a new slot, then sign in as Alpha `uat.staff` and request it. Try the same slot as Bravo: it must be unavailable. Nandi accepts; the learner and mentor exchange private messages. The learner cancels, then Bravo can request the released slot. A mentor decline also releases a pending slot. An unreserved slot can be withdrawn.
2. **Company isolation:** inspect invoices/customers as Bravo `uat.admin`, then switch to Alpha. Alpha must not see `BRAVO-SECRET-INVOICE` or Bravo's private customer. Changing query parameters must not change this.
3. **Invoicing:** as Alpha `uat.admin`, create a customer, create a draft with line items/tax/discount, issue it, record partial/full payments and inspect the printed invoice and journal effects. Repeat with `uat.viewer` to verify it can view but cannot manage the invoice.
4. **Purchasing and stock:** create a new supplier/purchase order, receive stock, inspect stock movements, create/post its supplier bill and record a payment. Use an active stock product and location.
5. **Sales:** create a customer sales order, fulfil it, inspect the stock change, create its invoice and record payment. Use a fresh reference such as `UAT-MANUAL-001`.
6. **Tasks and projects:** use `uat.worker` and `uat.peer` to create tasks, move cards, assign work and check comments/attachments. Project metadata and delete controls must still respect ownership.
7. **Per-user permissions:** as `uat.admin`, open Company team → Tool access and grant/revoke View or Manage for a selected user. Payroll is a separate grant. Confirm the result in that user's browser and restore the original grant after testing.
8. **Ordinary staff restrictions:** `uat.staff` must not access sensitive financial tools/payroll or perform marketing writes. `uat.worker` can manage marketing because of its explicit grant.
9. **Academy:** enrol in the short UAT course, save learning progress, complete its requirements, submit a diagnostic and register/cancel an event. Create a company discussion and reply from a colleague; Bravo must not see Alpha discussions.
10. **Invitations and verification:** invite a new synthetic email from the admin account, choose its role and check the pending invitation. The isolated site does not deliver real emails, so a real inbox test needs a separately configured SMTP environment and intended recipient. The documented `uat.*` accounts are already verified fixtures, not proof that a fresh signup can skip verification.

## Current data gaps

The snapshot is comprehensive about existing records; it is not a fully populated example of every feature:

- Bravo currently has no payroll run/payslip, documents or marketing campaign. Alpha has one pay run/payslip, one document and one campaign.
- Neither of these two businesses currently has course enrolments, module progress, quiz attempts, certificates, diagnostic submissions, event registrations or company forum posts/replies. Shared content exists; perform the workflows to create those user/company records.
- Marketing adverts, content schedules, metrics and outbound delivery/attempt records are empty in both businesses. Contacts/leads exist, and Alpha has a campaign/brand kit. Provider credentials are not seeded.
- Bank statements/reconciliation records, accounting periods, employee invitations and company API integrations are empty in both businesses.
- Stored notification rows in the test database are not evidence of real inbox delivery. Some resource/funding screens still contain illustrative content, as recorded in the readiness report.

## Effective tool permissions

These values were read from the current access policy and per-user grants. Alpha and Bravo currently have the same matrix. Changes made by an administrator will change it. Manage still respects record-level ownership.

| Tool | uat.admin | uat.staff | uat.worker | uat.peer | uat.viewer |
| --- | --- | --- | --- | --- | --- |
| marketing | Manage | View | Manage | View | View |
| tasks | Manage | Manage | Manage | Manage | Manage |
| clients | Manage | View | View | View | View |
| engagements | Manage | View | View | View | View |
| documents | Manage | Manage | Manage | Manage | Manage |
| communication | Manage | View | View | View | View |
| expenses | Manage | None | None | None | None |
| accounting | Manage | None | None | None | None |
| finance | Manage | None | None | None | None |
| billing | Manage | None | None | None | View |
| inventory | Manage | None | None | None | None |
| products | Manage | None | None | None | None |
| purchasing | Manage | None | None | None | None |
| sales | Manage | None | None | None | None |
| analytics | Manage | None | None | None | None |
| ai | Manage | None | None | None | None |
| alerts | Manage | None | None | None | None |
| centres | Manage | None | None | None | None |
| payroll | Manage | None | None | None | None |

## Test results and screenshots

- [Fresh mentor onboarding and deployment confidence](docs/uat/mentor-onboarding-2026-11-17/report.html): 12 browser groups, 14 screenshots, 66 relevant tests; production configuration findings included.

- [Mentor calendar: booking, acceptance, messages, cancellation and rebooking](docs/uat/mentor-calendar-2026-11-17/report.html): 391 full-suite tests, 42 focused checks and 11 browser workflow groups; 12 screenshots.
- [Mentor email-only registration/sign-in and verification](docs/uat/mentor-email-login-2026-11-17/report.html).
- [Invoicing workspace and system workflow report](docs/uat/invoicing-system-2026-11-17/system-report.html).
- [Production readiness and remaining work](productionreadiness.md).
- [Complete test-data inventory snapshot](docs/test-data-inventory-2026-11-17.json).

The reports record their own date and scope. Earlier reports precede later changes. Local test success does not mean the remote server has been deployed or every external integration has been exercised.

## Local data and restart notes

The existing workspace's isolated test database is `.company-backups/system-uat/system.sqlite3`; test uploads are under `.company-backups/system-uat/media`. Keep the database private: it was originally copied from the configured local database, and this guide inventories only the named dummy companies and mentor. Do not distribute the full database as a synthetic-only export.

The local helper `.company-backups/system-uat/server.py` is excluded from Git and is available in this existing workspace. **The test site is already running; restarting it is unnecessary for ordinary testing.** Its startup applies migrations, reapplies the `DEMO` trading seed and resets the documented `uat.*` account passwords. The seed rebuilds `DEMO` catalogue/trading records; do not rely on edits to those fixtures surviving a restart. Create new test transactions with your own `UAT-MANUAL` references.

To restart this existing test workspace after stopping its old port-5052 process, run from the project folder:

```powershell
.\.demo-venv\Scripts\python.exe -u -c "import runpy; runpy.run_path('.company-backups/system-uat/server.py', run_name='__main__')"
```

This is a restart instruction for the existing private dataset, not a complete bootstrap command for a fresh checkout. The calendar mentor and extra browser-created records are already in this dataset. General development setup notes are retained in [ReadME](ReadME). Python 3.12 and the pinned requirements are used by the current local environment.

## Complete per-company record counts

Counts include settings/audit rows as well as business transactions. Zero means no row currently exists for that company. Global catalogue/mentor schedule records are listed separately above.

| Record type | Alpha | Bravo |
| --- | ---: | ---: |
| `academy.Certificate` | 0 | 0 |
| `academy.ChatMessage` | 4 | 0 |
| `academy.Conversation` | 3 | 0 |
| `academy.CourseEnrollment` | 0 | 0 |
| `academy.DiagnosticSubmission` | 0 | 0 |
| `academy.EventRegistration` | 0 | 0 |
| `academy.ForumPost` | 0 | 0 |
| `academy.ForumReply` | 0 | 0 |
| `academy.MentorshipBooking` | 4 | 1 |
| `academy.ModuleProgress` | 0 | 0 |
| `academy.QuizAttempt` | 0 | 0 |
| `accounting.Account` | 14 | 13 |
| `accounting.AccountingPeriod` | 0 | 0 |
| `accounting.BankStatement` | 0 | 0 |
| `accounting.BankStatementLine` | 0 | 0 |
| `accounting.JournalEntry` | 19 | 1 |
| `accounting.JournalLine` | 48 | 2 |
| `accounts.EmailVerification` | 0 | 0 |
| `accounts.EmployeeInvitation` | 0 | 0 |
| `accounts.MentorIdentity` | 0 | 0 |
| `accounts.ToolAccessAudit` | 0 | 0 |
| `accounts.User` | 9 | 9 |
| `accounts.UserToolAccess` | 3 | 3 |
| `alerts.Alert` | 1 | 1 |
| `billing.BillingCustomer` | 7 | 0 |
| `billing.Invoice` | 6 | 2 |
| `billing.InvoiceLine` | 8 | 4 |
| `billing.InvoicingProfile` | 1 | 0 |
| `billing.NumberSequence` | 1 | 0 |
| `billing.Payment` | 7 | 1 |
| `centres.Centre` | 1 | 1 |
| `clients.Client` | 7 | 5 |
| `communication.CommunicationLog` | 4 | 4 |
| `companies.CompanyIntegration` | 0 | 0 |
| `companies.EmailNotification` | 18 | 4 |
| `documents.Document` | 1 | 0 |
| `documents.DocumentActivity` | 0 | 0 |
| `documents.DocumentLibrary` | 1 | 0 |
| `documents.DocumentVersion` | 0 | 0 |
| `documents.Folder` | 0 | 0 |
| `engagements.Engagement` | 4 | 4 |
| `expenses.Expense` | 2 | 1 |
| `expenses.ExpenseApproval` | 1 | 0 |
| `expenses.ExpenseCategory` | 2 | 1 |
| `finance.FinancialRecord` | 2 | 2 |
| `inventory.InventoryCategory` | 1 | 1 |
| `inventory.InventorySettings` | 1 | 1 |
| `inventory.ProductInventoryProfile` | 25 | 25 |
| `inventory.ReorderRule` | 25 | 25 |
| `inventory.StockLocation` | 3 | 1 |
| `inventory.StockMovement` | 121 | 116 |
| `marketing.BrandKit` | 1 | 0 |
| `marketing.DeliveryAttempt` | 0 | 0 |
| `marketing.MarketingActivity` | 0 | 0 |
| `marketing.MarketingAdvert` | 0 | 0 |
| `marketing.MarketingCampaign` | 1 | 0 |
| `marketing.MarketingContact` | 5 | 5 |
| `marketing.MarketingContent` | 0 | 0 |
| `marketing.MarketingLead` | 1 | 1 |
| `marketing.MarketingMetric` | 0 | 0 |
| `marketing.OutboundMessage` | 0 | 0 |
| `marketing.ProviderWebhookEvent` | 0 | 0 |
| `payroll.PayRun` | 1 | 0 |
| `payroll.PayrollEmployee` | 1 | 0 |
| `payroll.Payslip` | 1 | 0 |
| `products.Product` | 32 | 30 |
| `purchasing.GoodsReceipt` | 2 | 1 |
| `purchasing.GoodsReceiptLine` | 15 | 14 |
| `purchasing.PurchaseOrder` | 3 | 1 |
| `purchasing.PurchaseOrderLine` | 15 | 14 |
| `purchasing.PurchaseSequence` | 1 | 0 |
| `purchasing.Supplier` | 10 | 8 |
| `purchasing.SupplierBill` | 2 | 1 |
| `purchasing.SupplierPayment` | 1 | 1 |
| `sales.Fulfilment` | 3 | 1 |
| `sales.FulfilmentLine` | 5 | 3 |
| `sales.SalesOrder` | 3 | 1 |
| `sales.SalesOrderLine` | 5 | 3 |
| `sales.SalesSequence` | 1 | 0 |
| `staff.StaffProfile` | 4 | 4 |
| `tasks.Board` | 2 | 1 |
| `tasks.BoardColumn` | 6 | 3 |
| `tasks.Project` | 1 | 0 |
| `tasks.ProjectNotification` | 1 | 0 |
| `tasks.Task` | 3 | 1 |
| `tasks.TaskActivity` | 1 | 0 |
| `tasks.TaskAttachment` | 0 | 0 |
| `tasks.TaskComment` | 0 | 0 |
