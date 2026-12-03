# SME page assistants

Floating SME Bots are additional to Agent Studio and its existing agents, workflows,
knowledge uploads, compliance checks and run history.

## Use

Open **Agent Studio -> Page SME Bots** (`/ai/studio/page-bots/`) as a company
administrator. General settings apply across the application; save a workspace
override for an accounting, funding or other specialised assistant. Configure its
name, welcome message, instructions, enabled data collections, installed local
Ollama model, retrieval count and optional existing agent source selection.

The company context form saves business activities, industry, location and funding
priorities in the existing company/profile records, with a revision history.
Unknown details stay unknown. Funding results ask for missing profile facts.

The normal authenticated pages show a vector robot launcher. Ask questions, minimise
the panel, navigate away, return to the saved chat, select previous chats or start
another conversation. Follow-ups use prior questions to preserve the topic, while
retrieving current records again. Each answer exposes its supporting records.

## Run services

Apply the additive AI migration:

```powershell
python manage.py migrate ai
```

Keep the existing durable queue worker running independently of the web server:

```powershell
python manage.py run_ai_worker
```

Ollama must be running with `tinyllama:latest` (or the locally installed model
chosen by the administrator). The deployment-controlled `AI_OLLAMA_URL` is reused.
There is no cloud fallback for page bots. Disabling generated explanations gives
a retrieved-record response without a model call. Failed/unusable generations
show the retrieved evidence and a clear limitation.

## Data and retrieval

Knowledge sources now have an administrator-reviewed access label: restricted,
shared company guidance, accounting, finance, invoicing, expenses or payroll.
Existing uploads default to restricted (company administrators only). Set the
label under Knowledge Base -> Review preview before sharing guidance with staff.
Source preview/download, RAG retrieval and saved-answer access enforce the label.
Payroll-labelled sources are excluded from bots. Personal compensation and banking
questions are refused for all bot users; authorised payroll users use that workspace.
Salary-related passages are also filtered, including accidentally shared uploads.
These conservative text checks supplement explicit labels and database permissions;
administrators must classify confidential uploads correctly.

The backend orchestrates read-only tools; TinyLlama does not select SQL or execute
model-generated tools. A separate MCP server is not needed for the in-app widget.

- Saved company/profile facts are retrieved from the database on each run.
- Financial data reuses the existing financial adapter: seven recent ledger
  months, lifetime invoice totals by currency, expense status totals and estimated
  pipeline. These views are labelled separately and never combined as revenue.
- Operations include accessible project tasks and sales, purchasing, expense and
  inventory activity summaries. Products/services are searched separately.
- Current customer, engagement, marketing, document-metadata, communication, alert
  and department pages expose explicit business fields through curated adapters.
  Documents respect library ownership; file contents require reviewed Knowledge
  Base ingestion. Credentials, session tokens and individual payroll records are
  excluded. Other pages can still use approved company knowledge and configured
  financial/profile tools.
- BM25 scans the full approved company knowledge corpus and permission-filtered
  task/product candidates with bounded memory. There is no dense-vector embedding
  requirement. A linked agent restricts the assistant's knowledge-source selection;
  the bot's separately configured data capabilities control its business adapters.
- Funding pages rank published, nonexpired, nonwithdrawn stored directory entries
  using the question, industry, activities, interests and location. These are
  relevance matches, not eligibility decisions. Source dates, criteria and original
  application links remain visible. Refresh/import still uses the existing funding
  directory administration.
- Retrieved passages and previous messages are treated as data. Answers can be
  generated only after evidence is retrieved. Prompt instructions and limited
  citation/wording checks do not guarantee every small-model claim is correct.

## Background work and boundaries

`PageBot`, `BotConversation` and `BotMessage` are company-owned records. Conversation
messages link to `AIJob`, preserving the existing atomic claim, lease, retry/backoff
and fenced completion mechanism. The successful job's transient payload is cleared.
Browser navigation does not cancel a job. No request thread waits for generation.

The worker processes one job at a time per process. Start with one dedicated
`run_ai_worker` process alongside the web service and Ollama on a small host.
This keeps inference out of web requests and bounds simultaneous jobs for that
worker; it does not reduce the total CPU/RAM needed by the model. Additional
workers can increase inference contention on the same host, so only add them
after measuring memory, CPU and queue waiting time. Supervise the worker as a
separate service so it starts after reboot and restarts on failure. Queued work
waits until a worker is running. TinyLlama's generated wording still needs the
existing evidence checks and retrieved-record fallback; queuing does not improve
model accuracy.

The optional real-browser acceptance test is enabled with
`$env:SME_BOT_BROWSER_TEST='1'` before running
`python manage.py test apps.ai.test_page_bot_browser --noinput`.
It requires Chrome, Playwright, browser subprocess access and local sockets.

Conversation ownership is company plus requester, with workspace-bound follow-ups.
Request UUIDs prevent duplicate submissions. Overlapping questions in one active
conversation are rejected. PostgreSQL row locks serialise conversation writes;
SQLite lock contention returns a retryable response rather than an unhandled error.

Current company, verification, workspace and AI permissions are checked again at
execution. Answers and supporting records are hidden after relevant permission,
source-review, source-selection or record-access changes. History is retained as
a snapshot, not silently substituted for current facts. AI View access permits
private conversation; configuration and profile changes require company admin
and AI Manage access. Other business records remain read-only to the assistant.

The widget polls every five seconds while the document is visible. Recent activity
is restored from the server; session storage holds only the open/minimised preference.
The widget shows 30 recent conversations and the latest 60 turns of a selected chat.
Older records remain in the database.

## Verification

Server-side scope guards refuse code/SQL/script generation, requests for other
companies' private records, company-filter overrides, hidden instructions or
credentials, direct write/send/payment requests and explicit unrelated topics.
Refusals run before company retrieval or model calls and also apply to follow-ups
and existing agents. Model instructions repeat the boundaries; generated code is
checked before display. Prompt pattern checks supplement company and record
permissions; they are not a replacement for those enforced data boundaries.

```powershell
python manage.py test apps.ai.test_bot_policy apps.ai.test_page_bots apps.ai.test_background apps.ai.test_small_rag apps.ai.test_studio apps.ai.test_response_presentation --noinput
node tests/browser/test_page_bot_widget.cjs
python manage.py test apps.ai.test_page_bot_browser --noinput
```

The explicit browser test uses Playwright and installed Chrome against an isolated
test database. It checks navigation during queued work, restored answers and
follow-ups, saved chats, mobile panel bounds and the admin settings flow.
