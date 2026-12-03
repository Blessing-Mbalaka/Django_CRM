# SME bot testing and integration update

## Compliance navigation and missing details

Business activities and context has a Refine with AI action. It queues the current text for the configured Ollama or approved Gemini provider and returns a draft in the same editable field. The owner can restore previous text, edit the draft and explicitly save company details. Concurrent edits are preserved until the owner chooses Apply refinement. No financial figures, profile changes or compliance claims are saved by this action.

Refinement uses a small application-owned vocabulary of business process areas, with APQC's process-framework overview as a terminology reference: https://www.apqc.org/process-frameworks . The application codes are not official APQC identifiers. This is professional wording and process-area mapping, not a measured international benchmark assessment or certification. The model is instructed to preserve stated facts and label proposed processes as suggestions. Owners must review generated wording before saving it.

The bot's seven sections are sidebar navigation items with individual routes, rather than the former horizontal tabs. Company details are at `/ai/studio/business/`.

Compliance Advisor uses built-in official-source rules and declared company facts by default. It does not require textbook uploads, a live website, a running queue worker or a language model for the normal screening report. AI explanation is optional. Missing required profile or turnover details produce an explicit list and a link to Company & Compliance; even an AI-explanation request uses the direct missing-information report until those details are present. False and zero declarations are valid values and are not treated as null.

The advisor distinguishes an empty library from unverified uploads, explains that documents are optional for initial compliance screening, and hides website input when the selected agent has no browser tool. Background jobs show elapsed time and their actual available execution stage, including whether they are waiting for a worker, retrying or waiting for Ollama.

Updated 24 November 2026. Run the normal SME Django app. The bot is a company-scoped tool at `/ai/studio/`.

## Start the web app and worker

From the CRM project folder, start the normal web server:

```powershell
.demo-venv\Scripts\python.exe manage.py runserver
```

In a second terminal, start the queue worker:

```powershell
.demo-venv\Scripts\python.exe manage.py run_ai_worker
```

Keep Ollama running with `ministral-3:3b` installed. AI Configuration selects the company model. The two demo companies now use Ollama and that model; real model execution could not be verified because the local Ollama endpoint was unreachable from the execution environment. No model response was substituted during that check.

## Verified demo accounts

`sme-bot-alpha` and `sme-bot-beta` each have `bot.admin`, `bot.manager` and `bot.staff`. The synthetic accounts are active, have confirmed email state and have no pending invitation. Normal application email verification remains enabled. Both `bot.admin` accounts passed the actual login POST and redirected to Academy with authenticated sessions.

Passwords are in `.company-backups/sme-bot-demo.json`, excluded from source control. Use `bot.admin` for the full owner/admin configuration workflow. Staff are deliberately denied the financial AI workspace unless their company administrator grants access. Company administrators configure credentials, source verification and compliance facts; authorised managers can use/manage agents under existing tool permissions. There is no cross-company bot administration endpoint.

To repair only the synthetic test accounts and reapply their local model settings:

```powershell
.demo-venv\Scripts\python.exe manage.py prepare_bot_testing
```

This development-only command does not pre-approve real registrants.

## Domain library

Knowledge Base supports company-owned domains, creation and renaming, dynamic source-count badges, domain filtering, title filtering and review-status filtering. Select a domain when uploading. Domains and sources remain private to their company. The classification endpoint also allows reassigning an existing source.

PDF, DOCX, TXT and Markdown ingestion performs conservative cleanup and chunking in the background. Uploaded sources remain pending until an administrator reviews the cleaned text, rights and provenance. Agents retrieve only their selected verified sources.

Fast BM25 text retrieval works without an embedding model. Optionally specify an installed Ollama embedding model, such as `embeddinggemma`, in AI Configuration before upload. Ingestion requests embeddings in batches of 16 chunks and persists vectors and their model name. Existing embedded batches are reused during retry. Retrieval combines BM25 with cosine similarity when matching vectors are available; if the embedding service fails, text retrieval remains available. No embedding speed benchmark has been measured on this machine. Existing documents uploaded before enabling embeddings need to be uploaded again to index vectors.

## Durable background tasks

The frontend queues document uploads and advisor runs. The database stores jobs so closing the page does not lose pending work. A separate `run_ai_worker` process executes jobs; queued work waits until that worker is running.

Claims use conditional updates and lease tokens. Ingestion refreshes its lease between embedding batches. Failed jobs retry automatically up to three attempts with backoff; exhausted jobs show their failure and a Retry control in Background tasks. Run request keys are deduplicated in the queue and execution layer. Completed job payloads are cleared; failed job payloads remain available for retry. Queue status and results are private to the requester and company. Worker execution rechecks identity, verification and tool access.

This is a database-backed queue, not Redis/Celery or a production throughput benchmark. Provider requests are bounded by transport timeouts. The application should use a managed worker process and an appropriate production database for deployment. A lease cannot prevent every duplicate external provider request after a worker interruption; runs remain read-only and financial transactions are not executed by agents.

## Textbook for ingestion testing

**Fundamentals of Business, 4th edition**, adapted by Ron Poff, Virginia Tech Publishing, 2023:

https://pressbooks.lib.vt.edu/fundamentalsofbusiness4e/

License and attribution:

https://pressbooks.lib.vt.edu/fundamentalsofbusiness4e/front-matter/copyright-and-license-information/

The publisher identifies this edition as CC BY-NC-SA 4.0, with separately licensed third-party items. It covers entrepreneurship, management, operations, HR, marketing and accounting. Use within its noncommercial terms for testing; do not assume permission for a commercial service. The book has been located and its license checked; it has not been downloaded, ingested or verified in the app.

For a first small ingestion test, use an authorised text extract from an accounting or operations chapter. Include title, author, chapter, original URL and license. Upload as Textbook under the appropriate business domain, review the cleaned preview, verify it, and attach it to an agent. Begin with one chapter to measure parsing and embedding time before ingesting a full book.

## Validation

The latest AI, queue and navigation suite passed **58 tests**. It covers company isolation, source review, live ledger calculations, permissions, compliance, declared financials, queue completion and retries, duplicate request handling, background ingestion with controlled embedding responses, private job access and Ollama response validation with controlled provider output.

Test log: `docs/uat/sme-bot-current-tests.txt`.

Earlier existing-app regression checks passed 73 tests; that run predates the queue additions. Django system checks and frontend syntax checks passed. Migrations through `ai.0005` were applied. Both company-admin logins were checked through the normal login flow.

Live Ollama generation, measured embedding performance, live external textbook ingestion and browser screenshots remain unverified. The earlier browser attempt could not reach the loopback preview. These limitations are not counted as passed tests.


## Bot feedback and Ollama failures (24 November 2026)

The seven bot sections share toast feedback for button actions, submitting forms, invalid fields, completed saves, and request failures. Background task status changes announce completion, automatic retries and final failure. Duplicate identical notifications within 1.5 seconds are suppressed; existing inline errors remain available. File uploads have no client request deadline; ordinary API requests have a 60-second deadline. Closing or timing out a request does not cancel queued work.

Confirmed Ollama memory allocation failures show: "AI is not ready: there is not enough available system memory or GPU memory to load this model. Please try again later, close other applications, or select a smaller model." Busy service, missing model, connection failure, timeout and stopped model runner receive different guidance. A stopped runner alone is not diagnosed as insufficient RAM. Raw provider paths and internal errors are not displayed. The AI configuration summary now labels Ollama as Ollama.

Validation: 29 focused Django tests passed across Ollama errors, background jobs, business refinement and compliance navigation. The memory-shortage integration test simulates the provider response, exercises all three attempts, checks the owner-visible job error, and confirms that saved company activities are preserved. Shared JavaScript request and action checks passed, as did syntax checks for all four bot scripts. Evidence: `docs/uat/sme-bot-feedback-tests.txt`; JavaScript checks: `node tests/browser/test_sme_feedback.cjs`.

These checks use controlled provider responses, not live Ollama generation or browser screenshots. Reload the bot page to load the new JavaScript. Restart any running AI worker to load the new Python provider handling; the command remains `python manage.py run_ai_worker` using the project's environment.


## Gemini diagnostic update - 24 November 2026

Added owner-only Test saved Gemini connection in AI Configuration. It uses the saved encrypted key, lists Flash models visible to that key, and tests structured output with synthetic text only. It does not change the selected model or send company records. Gemini generation now requests the required answer/recommendations/citations schema and reports token-limit truncation and empty answers explicitly. Increased the response token ceiling from 2,500 to 8,192; live latency and quota effects remain unmeasured. Controlled parser/schema/truncation checks and authenticated/anonymous endpoint checks passed. Django system checks and JavaScript syntax passed. Live shell requests failed with ConnectionError under restricted network access; native browser input failed with coordinate input geometry unavailable. No live Gemini completion has been verified, and the configured model remains unchanged. Reload the app; restart the AI worker before retrying jobs.


## Local RAG and answer-loading update

Company AI Configuration now has an explicit local fallback switch, enabled for Original Company at the owner's request. Gemini or the primary Ollama provider can fall back to tinyllama:latest, then to the existing extractive evidence report. TinyLlama uses plain text with a 2,048-token context, a 256-token response ceiling, two CPU threads and unload-after-request. It receives no tool declarations or JSON-format requirement. Model-generated references outside retrieved identifiers are rejected. Retrieved citations are provenance, not proof of generated-answer faithfulness.

Company calculations are performed by permission-checked application code. The small model receives document excerpts only. Calculated company figures are inserted into the final response using the application's strings; the model does not rewrite those fields. With no matching uploads, company data can be returned directly without invoking a model. Retrieval retains existing company, source-selection, verification and rights checks. No uploaded document becomes verified automatically.

Optional embeddings use sentence-transformers/paraphrase-MiniLM-L3-v2 on CPU in batches of eight, with a 256-token encoder window. BM25 still searches complete chunk text. Requests load this model only from local cache. Setup command: python manage.py prepare_rag_embeddings. The optional --company COMPANY_CODE flag embeds existing readable chunks for that company only. If sentence-transformer loading fails during ingestion, the document remains available for review and BM25, with an embedding warning. Existing Ollama embedding behavior is preserved.

The new answer overlay uses an indeterminate animation and task-based messages, with no invented percentage or model names. It covers advisor requests, upload processing and company-description refinement. Continue browsing dismisses the overlay without cancelling work. Reduced-motion preferences are respected. Buttons recover after success or failure.

Validation: 52 backend tests passed in the focused studio/background/library/fallback run; six final small-RAG checks passed, including direct company-variable rendering, no-upload behavior and recoverable embedding memory errors. Four navigation tests and JavaScript feedback/loading checks passed. Live TinyLlama generated a response to synthetic source text in approximately 5.3 seconds; a demo-company integration run completed with two retrieved sources in approximately 15.4 seconds. These are individual observations, not performance or answer-quality benchmarks. The integration run exposed financial rewriting by the small model; the final implementation subsequently removed company figures from its prompt and added tests for direct rendering. Current live integration is checked again after that correction.

Evidence files: docs/uat/sme-tiny-rag-tests.txt, docs/uat/sme-small-rag-final-tests.txt, docs/uat/sme-loading-tests.txt, docs/uat/sme-tinyllama-live-test.txt, docs/uat/sme-tinyllama-integration-live.txt. Sentence-transformer setup status is recorded separately after installation. No browser screenshot is claimed: earlier native input failed.

Final local RAG recheck: demo-company run 7 completed with provider ollama_tinyllama_rag, two retrieved sources and no execution error in 19.5 seconds after removing company figures from the model prompt. Exact figures are appended by application formatting. Evidence: docs/uat/sme-tinyllama-final-live.txt. Six final small-RAG checks and loading JavaScript checks passed. Embedding setup was attempted but the sentence-transformer package was not yet available; prepare_rag_embeddings returned a controlled CommandError and BM25 remained usable. The dependency installation session was still pending at this checkpoint. Restart the existing AI worker after these Python changes; refresh the page for the loading overlay.


## TinyLlama compliance routing correction

Selecting Ollama/tinyllama now requests the model explanation even if the legacy optional compliance checkbox is false. The API keeps that request on the background queue; the execution layer normalizes the same intent for direct calls and retries. Missing required company details retain the existing fill-details flow. With complete details and no uploads, built-in compliance findings are supplied as bounded context to TinyLlama. Exact company data remains formatted by the app. Model failures still produce an explicit extractive fallback with the failure reason, rather than claiming generation succeeded.

Live Original Company run 9 completed using ollama_tinyllama_rag / tinyllama:latest in 15.97 seconds, with zero uploaded sources and no execution error. Evidence: docs/uat/sme-tiny-compliance-live.txt. The regression checks cover a background request with the checkbox false, recorded model/provider, and no-upload context. Restart a long-running AI worker to load this correction. Sentence-transformer dependencies subsequently installed, but the model-preparation command did not succeed; semantic embeddings remain unverified.


## Default model and six-model live comparison

TinyLlama is now the model default for new configuration records, blank Ollama selections, frontend defaults and demo preparation. Original Company remains explicitly saved as tinyllama:latest. Migration ai.0008 is applied. All 93 AI tests passed. All six installed models completed bounded live checks; results and limitations are in docs/Local_Model_Benchmark.md, with raw responses in docs/uat/sme-local-model-benchmark.json. TinyLlama answered the supported fact quickly but overstated a missing date as nonexistence. Ministral answered both questions correctly with a slower first request. This is not a general quality benchmark.


## Evidence-check animation

TinyLlama generation emits a persisted progress-85 event before reference, repetition/truncation and targeted missing-information/VAT wording checks. The overlay maps this to Checking against your sources. Successfully checked results carry evidence_check metadata and show a brief completed-check animation before rendering. Continue browsing stays respected. The final response states that limited checks do not verify every claim; no same-model agreement or general factual accuracy is claimed. Seventeen targeted tests and JavaScript feedback/syntax checks passed. Evidence: docs/uat/sme-evidence-animation-tests.txt and docs/uat/sme-evidence-check-live.txt.


## Readable repaired responses and findings table

TinyLlama replies now carry a concise response plus structured evidence_rows. If a model draft fails, the app assembles a readable summary, follow-up actions and supporting rows from the already scoped findings. It does not claim a failed model generated that summary: response_mode is assembled_from_findings and provider remains extractive_rag. Exact financial amounts remain application-formatted. The frontend renders a filterable, horizontally scrollable table with findings, supporting information, next steps and source links. All external text uses textContent and links require HTTP/HTTPS. Duplicate source cards and recommendation blocks are omitted for structured-table replies; metrics are expandable. Earlier exported runs retain their original layout/data.

Live Original Company run 11 completed with no execution error. Its repaired summary covers six screening areas, five follow-up flags, and six evidence rows. Evidence: docs/uat/sme-readable-response-live.txt. The 99-test AI suite passed before the final financial-row addition; two separate presentation tests cover summary/action construction and preserving exact/unknown financial values. JavaScript syntax and feedback checks passed. Browser appearance was not independently screenshot-verified. Restart the worker and refresh the page.


## Partial answers and bounded follow-up conversations

Repaired responses explain the supported findings and explicitly state that missing facts and unsupported conclusions cannot be confirmed. No numeric confidence score is invented. Follow-ups use parent_run_id; history exports include that link. The API and execution layer require the same company, requester and agent/workflow and recheck access to underlying modules. The previous question/answer is bounded and used only to identify the topic; current scoped tools and source retrieval are executed again. A bounded root topic keeps pronoun-only follow-ups in context without accumulating an unlimited transcript. Explicit unrelated topics remain rejected.

The UI continues the latest successful run, offers Ask a follow-up on historical completed reports and New conversation to reset context. Changing the selected agent resets the conversation. The full 104-test AI suite passed, including fresh ledger amounts after a follow-up, cross-company rejection and continued scope enforcement. Evidence: docs/uat/sme-follow-up-tests.txt and docs/uat/sme-follow-up-live.txt. JavaScript syntax and feedback checks passed. Restart the worker and refresh the page.


## Source downloads and finance/model configuration check

Migration ai.0009 retains original uploaded documents in private storage with an original filename. Small synchronous uploads save the original; queued uploads transfer ownership of the existing disk file without a second large copy. Worker completion clears the queue file reference but does not remove an original owned by a source. New source records expose a company-authenticated download action with attachment disposition, nosniff and private/no-store caching. Original storage paths are not exposed. Library rows, source previews and retrieved-source tables offer Download original links. No PDF iframe was added. Originals already deleted by older ingestion cannot be recovered; their preview states that the original was not retained.

Saved Original Company configuration was checked: Ollama / tinyllama:latest, fallback enabled. Latest user run 13 had completed but was scope-routed for Please help me with my finances. Finances is now recognised. Requests for financial records sent to an agent without financial tools offer a Finance Advisor switch instead of reading unselected tools. Finance Advisor was created for Original Company with financial/operations/knowledge tools. Live run 14 completed with financial tools and an assembled report; no document-grounded model generation was claimed for the no-upload case. Configuration, context, sources, agents, job lists and the latest requesting user's run endpoint returned HTTP 200 during inspection. The earlier transient HTTP 500 was not reproduced and its historical cause is not established.

Tests cover exact PDF download bytes, attachment headers, synchronous/queued retention, cross-company and anonymous denial, and financial-agent routing. Evidence: docs/uat/sme-download-model-tests.txt and docs/uat/sme-finance-routing-live.txt. Restart the web server/worker and refresh the page for schema and frontend changes.


## Plain-language compliance advice

Replaced abstract counts and repeated confidence boilerplate with an owner-facing checklist. Each flagged item names the actual record to check, where to check it and what confirmation to add. Current linked data that cannot confirm a filing is described as Not confirmed in the app, never assumed unfiled. Missing due dates are explicitly explained so the checklist is not mistaken for deadline prioritisation. The table is labelled What to check and what to do with Item & status, What the records show, What to do, and Where to check columns. Unsupported raw model wording is not prepended to the structured compliance response. No new statutory thresholds or due dates were invented.

The new wording was generated from the live Original Company compliance snapshot; preview is in docs/uat/sme-plain-compliance-preview.txt. New responses receive the updated wording; existing saved reports retain their original text. Test evidence: docs/uat/sme-human-readable-tests.txt. Restart the AI worker and run a new screening.
