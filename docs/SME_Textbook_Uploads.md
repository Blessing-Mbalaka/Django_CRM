# Large textbook uploads and query routing

The application accepts textbook files up to 300 MiB (314,572,800 bytes). Large files are saved privately to disk, not base64-encoded into the queue database. Django streams file parts over 2 MiB to temporary disk. Files above 10 MiB always use the background queue, even if a caller omits the background flag.

PDF extraction reads pages from the uploaded file. TXT and Markdown are decoded incrementally in 256 KiB sections. DOCX paragraphs are parsed incrementally. Ingestion cleans 32 sections at a time, inserts chunks in batches, and keeps overlap between adjacent chunks and pages. Page/section locators are retained. The old 500-page, 2-million-character and 5,000-chunk limits are replaced; no fixed chunk-count cutoff remains. Search scores the entire selected verified corpus in bounded batches rather than considering only its first 10,000 chunks. Only the top relevant passages are sent to the model, not the entire textbook.

Explicit extraction safeguards remain: 20,000 PDF pages, 100 million extracted characters, 100 MiB decompressed content per PDF page and 512 MiB DOCX body XML. Exceeding these limits fails visibly rather than silently indexing only part of the book. Split exceptional books into volumes. Image-only PDFs still require OCR first. A 300 MiB file can contain much more or much less extractable text depending on its images and encoding.

The review preview shows the first 100,000 characters and labels that limit. All extracted text is retained as chunks. Reviewers can sample later chunks through `GET /api/v1/ai/studio/sources/{id}/chunks/?page=2`. Indexing or failed sources cannot be retrieved; completed ingestion still requires human verification.

The advisor has an optional Optimise search wording toggle. It preserves the original question in history and exposes the search wording used. The current deterministic optimiser removes filler words and expands a small business-synonym vocabulary. It is not an LLM query-rewriting model. Greetings and clearly unrelated questions are handled before financial tools, web fetching or model generation. Unrelated questions receive a domain redirect and clickable suggested business queries. Knowledge-only questions without supporting verified material receive an evidence-missing response rather than an ungrounded generated answer. Scope routing is conservative vocabulary matching, not a guarantee of perfect semantic classification; ambiguous questions may require rephrasing.

Restart both the normal Django server and `manage.py run_ai_worker` after updating. Migrations through `ai.0006` are required and were applied locally.

If deployed behind Nginx, configure the active SME server block with sufficient multipart overhead:

```nginx
client_max_body_size 310m;
client_body_timeout 300s;
```

Restart/reload that deployment's proxy after validation. Proxy configuration is not controlled by this local repository. Other hosting gateways must also permit a 300 MiB file plus multipart overhead. Adequate temporary and private upload disk space is required. No full-size 300 MiB browser upload or processing-speed benchmark is claimed by the automated checks.
