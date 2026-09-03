# Project Review - DocuSense AI

Self-review performed after building and testing the application. This
documents what was tested, what was fixed during review, and what
limitations remain. Nothing here is hidden or glossed over.

## What was tested

- Cold start with **zero** AI provider keys configured - server boots,
  `/api/health` returns 200, dashboard/all 9 pages render, uploads and
  deterministic extraction work fully; AI-dependent actions (`/analyze`,
  `/question`, `/compare`) return a clear `success: false` with an
  actionable message instead of erroring.
- Upload + full pipeline for **all 8 supported formats**: `.txt .md .csv
  .json .docx .pdf` (text-layer) plus `.png` and an image-only `.pdf`
  (both routed through OCR). All 8 fictional sample documents classify to
  the correct document type.
- OCR fallback: an image-only PDF page and a PNG both correctly triggered
  Tesseract OCR (`ocr_used: true`); temporarily removing the Tesseract
  binary from `PATH` was simulated and confirmed to degrade to a clear
  "OCR engine not installed" message rather than crashing.
- Security/error handling: rejected `.exe` upload, empty file, an
  11 MB file against a 10 MB limit, a path-traversal filename
  (`../../etc/passwd.txt` - stored safely as `passwd.txt` metadata under a
  random UUID filename, no traversal occurred), a corrupt PDF, a corrupt
  DOCX, and malformed JSON - all failed gracefully with descriptive
  `status: failed` messages, no stack traces returned to the client.
- Document lifecycle: rename (PATCH), re-extract, delete, and confirmed a
  deleted document 404s afterward.
- Exports: JSON, CSV, and Markdown report generation all verified against
  a real processed document.
- Document comparison (Policy v1 vs v2): deterministic diff correctly
  identified the changed effective date, added/removed sections, and
  produced a text-similarity score, entirely offline (no AI configured).
- AI router logic (unit-tested with monkeypatched providers, since no real
  API keys are available in this environment): confirmed the fallback
  chain switches providers on failure with the correct user-facing message
  ("OpenAI unavailable - switched to Claude."), confirmed the malformed-
  JSON same-provider retry path, and confirmed the all-providers-fail path
  returns a controlled error.
- All 9 frontend pages (`/`, `/documents`, `/upload`, `/extract`,
  `/compare`, `/qa`, `/reports`, `/providers`, `/settings`) plus the
  document detail page return HTTP 200 with no template errors; a
  nonexistent document ID renders a clean 404 error page instead of a
  traceback.

## Issues found and fixed during review

| Severity | Problem | Fix |
|---|---|---|
| Medium | The invoice/reference-number regex used a global `re.IGNORECASE`, which also affected the `[A-Z0-9-]` character class and caused it to match ordinary lowercase prose (e.g. "please **quote the**..." was captured as a fake reference number). | Rewrote the pattern to scope case-insensitivity to the keyword only (`(?i:...)`) while keeping the reference-code character class case-sensitive and requiring at least one digit, via a lookahead. |
| Low | The phone-number regex could match fragments of invoice/reference numbers (e.g. `INV-2026-0142` partially matched as a phone number). | Added a check that a phone candidate isn't a substring of an already-matched reference/date, and requires at least one separator character. |
| Low | The Title-Case "people" heuristic picked up table headers like "Qty Unit Price Line Total" as a false-positive name. | Added a stopword list of common business/document header terms that disqualifies a candidate. |
| Cosmetic | Provider display names rendered as `"Openai"` / `"Anthropic"` (via `.title()`) instead of `"OpenAI"` / `"Claude"` in status/test messages. | Introduced a `PROVIDER_LABELS` map used consistently across `ai_providers.py` and `ai_router.py`. |
| Cosmetic | The document detail page's browser tab title always showed "DocuSense AI · DocuSense AI" instead of the filename. | Added a `{% block title %}` override on that template. |

## Remaining known limitations (by severity)

**Medium**
- **No authentication/authorization layer.** Anyone who can reach the
  deployed URL can upload, view, and delete all documents. This is a
  portfolio project, not a hardened multi-tenant SaaS - see `SECURITY.md`.
  If deployed publicly with real documents, add an auth layer first.
- **AI provider calls were validated with unit tests and monkeypatched
  responses, not live API calls**, because no real API keys are available
  in this build/review environment. The HTTP request construction, error
  classification (401/403 -> invalid key, 429 -> quota/rate limit, timeouts,
  network errors), and JSON-response parsing were implemented against each
  provider's documented API shape and exercised with simulated responses,
  but a first real run against live OpenAI/Anthropic/Gemini endpoints is
  recommended before relying on it, in case a provider's exact response
  schema has since changed.
- **Render filesystem persistence.** SQLite + local `data/uploads/` is the
  default and works for local/demo use, but is not guaranteed to survive a
  Render redeploy. Documented clearly in README/INSTRUCTION/SECURITY;
  `DATABASE_URL` supports pointing at PostgreSQL for durability, but object
  storage for uploaded files is not yet implemented (see Future
  Improvements).

**Low**
- **PDF table extraction is a heuristic**, not a layout-aware table engine.
  It only detects tables when lines have a consistent whitespace-separated
  column count across 3+ consecutive lines - genuinely complex or
  borderless PDF tables will correctly report "no table could be reliably
  extracted" rather than guessing.
- **The regex "people" entity extractor is deliberately conservative** and
  will under-detect names in unusual formatting (e.g. "SURNAME, First")
  rather than over-detect and risk noise. AI-based entity extraction (when
  configured) supplements this.
- **No background task queue.** `FastAPI BackgroundTasks` runs extraction
  in-process, which is appropriate for a single-instance Render Free/Starter
  deployment as specified, but would not scale to high concurrent upload
  volume without moving to a real task queue (documented as a Future
  Improvement).
- **OCR accuracy** depends entirely on Tesseract and input image quality;
  DocuSense does not post-process or spell-correct OCR output, by design
  (to avoid fabricating text that wasn't actually recognized).

**Cosmetic / Nice-to-have**
- Charts on the dashboard are hand-rolled minimal SVG/CSS bar and line
  charts (no charting library) - functional and dependency-free, but
  visually simpler than a full charting library would produce.
- No automated test suite (pytest) is included; testing for this review was
  performed via live `curl` requests against a running instance plus
  targeted Python unit checks of the regex/AI-router logic. Adding a
  `tests/` suite with `pytest` + `httpx.AsyncClient` would be a natural
  next step for long-term maintenance.

## Repository size & file count

- Total size (excluding `venv/`, `__pycache__/`, and runtime-generated
  `data/uploads/*` and `data/docusense.db`): **~400 KB**, well under the
  20 MB target.
- File count (excluding `venv/`): **48 files**, well under the 100-file
  target.

## Final assessment

The core pipeline (validation -> extraction/OCR -> classification ->
entity/field extraction -> table extraction) is fully functional and fully
offline-capable, matching the spec's requirement that this be a document
intelligence platform first and an AI wrapper second. The AI layer
(summarization, risk analysis, Q&A, comparison narrative, multi-provider
fallback) is implemented to the documented provider APIs and unit-verified,
but - being unable to call real OpenAI/Anthropic/Gemini endpoints in this
environment - has not been exercised against live traffic. Confirming that
before a public/portfolio demo is the single most important next step.
