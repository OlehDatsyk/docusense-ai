# DocuSense AI

**AI-Powered Document Understanding, Extraction & Analysis**

DocuSense AI is a document intelligence platform: upload a business document
and it validates the file, extracts its text (with OCR fallback for scanned
content), classifies the document type, pulls out entities and document-type
specific fields, detects tables, and - when an AI provider is configured -
generates a summary, risk assessment, and lets you ask questions or compare
two documents. It is built to keep working, in a reduced but fully honest
form, even with **zero AI providers configured**.

Built by **Oleh Datsyk**.

---

## Overview

DocuSense AI is not a PDF chatbot and not a thin wrapper around one AI
provider. Its core value is a deterministic document-processing pipeline -
text/OCR extraction, classification, entity extraction, field extraction,
table extraction - that runs entirely offline. AI (OpenAI, Anthropic Claude,
or Google Gemini) is layered on top to add summaries, risk analysis, Q&A and
document comparison narrative, with automatic fallback between providers.

## Features

- Multi-format document upload with strict validation (extension allow-list,
  size limit, safe randomized storage filenames, path-traversal prevention)
- Text extraction for PDF, DOCX, TXT, Markdown, CSV, JSON
- OCR for PNG/JPG images and scanned PDF pages (Tesseract), with graceful
  degradation when the OCR engine isn't installed
- Deterministic document classification (14 document types) with confidence
  and evidence, refined by AI when configured
- Deterministic entity extraction (people, organizations, dates, emails,
  phone numbers, URLs, amounts, references) via regex - always available,
  never depends on AI
- Document-type-specific field extraction (invoices, receipts, CVs,
  contracts, reports) - every field is `null` rather than invented when not
  present in the text
- Table extraction (native for CSV/DOCX, conservative heuristic for PDF) with
  CSV/JSON export
- AI-powered summaries, key points, action items, deadlines, risk indicators,
  and open questions - clearly labeled as AI interpretation
- Document Q&A grounded strictly in the document's extracted text
- Document comparison (deterministic diff + AI narrative) for version-vs-
  version workflows
- Multi-provider AI router (OpenAI / Claude / Gemini) with automatic
  fallback, structured-JSON validation and repair, and full call logging
- Dashboard with live stats and charts, sourced entirely from the database
- Export to JSON, CSV, and Markdown reports
- Light/dark mode, responsive layout, no Node.js build step required

## Document Intelligence Architecture

```
DOCUMENT
  │
  ▼
VALIDATION (extension, size, MIME hint, safe storage)
  │
  ▼
TEXT / OCR EXTRACTION (PyMuPDF / python-docx / csv / json / Tesseract)
  │
  ▼
DOCUMENT TYPE DETECTION (keyword-scoring heuristic, refined by AI)
  │
  ▼
STRUCTURE ANALYSIS (pages, tables)
  │
  ▼
ENTITY / FIELD EXTRACTION (regex - always runs, never invents values)
  │
  ▼
TABLE / VALUE EXTRACTION
  │
  ▼
AI ANALYSIS (summary, risks, action items - optional, additive)
  │
  ▼
STRUCTURED RESULT (Pydantic-validated JSON)
  │
  ▼
EXPORT / REPORT (JSON / CSV / Markdown)
```

Raw (regex) extraction and AI interpretation are always stored and displayed
**separately** so you can see exactly what came from the document versus
what the AI inferred.

## Supported Formats

| Format | Extraction method |
|---|---|
| PDF | PyMuPDF text layer, with automatic OCR fallback per page |
| DOCX | python-docx paragraphs + native tables |
| TXT / Markdown | Direct read |
| CSV | Native `csv` module parsing (becomes a table) |
| JSON | Validated and pretty-printed |
| PNG / JPG / JPEG | OCR (Tesseract via pytesseract) |

## OCR

OCR uses [Tesseract](https://github.com/tesseract-ocr/tesseract) via
`pytesseract`. If the Tesseract binary is not installed on the host,
DocuSense AI does **not** crash - it reports "OCR engine not installed" on
the affected document and continues without OCR. See `INSTRUCTION.md` for
installation steps per OS.

## Structured Extraction

Every AI response is validated against a Pydantic schema
(`schemas.AIStructuredResult`). If a provider returns malformed JSON,
DocuSense attempts to repair it (strip markdown fences, extract the first
`{...}` block), retries once, then falls back to the next configured
provider. If nothing succeeds, a controlled error is returned - never a
crash, never fabricated data.

## Document Classification

Fourteen document types (invoice, receipt, contract, CV/résumé, policy,
report, letter, meeting notes, form, academic document, technical document,
financial document, legal document, other) via a keyword-scoring heuristic
that always runs offline, with evidence shown in the UI. AI can refine the
classification when it is more confident.

## Entity Extraction

Regex-based extraction of people (conservative heuristic), organizations,
dates, emails, phone numbers, URLs, currency amounts, and invoice/reference
numbers - always runs, always shown as "Raw Extraction". AI-derived entities
are stored separately, tagged `source: ai`.

## Table Extraction

CSV and DOCX tables are parsed natively. PDF tables are only reported when a
conservative column-alignment heuristic finds a genuinely tabular block of
text - DocuSense states plainly when no table could be reliably extracted
rather than fabricating one.

## AI Providers

DocuSense AI supports three providers, called directly over each provider's
REST API via `httpx` (no heavyweight SDKs):

- **OpenAI** (`OPENAI_API_KEY`, default model `gpt-4o-mini`)
- **Anthropic Claude** (`ANTHROPIC_API_KEY`, default model
  `claude-3-5-haiku-20241022`)
- **Google Gemini** (`GEMINI_API_KEY`, default model `gemini-1.5-flash`)

## Fallback Architecture

"Automatic" mode tries providers in order (`PRIMARY_AI_PROVIDER` first, then
the other two), moving to the next provider on any failure - missing/invalid
key, quota/rate limit, timeout, network error, malformed response, or
unavailable model. The UI shows plain-language status like *"OpenAI
unavailable - switched to Claude."* Every call is logged (provider
requested/used, fallback flag, latency, success) without ever logging
secrets or full document text. The app stays fully functional for
extraction/classification/entities even with **zero** providers configured.

## Technology Stack

- **Backend:** FastAPI, SQLAlchemy, Pydantic, Uvicorn
- **Extraction:** PyMuPDF, python-docx, Pillow, pytesseract
- **AI:** direct REST calls via httpx (OpenAI / Anthropic / Gemini)
- **Frontend:** Jinja2 templates, vanilla JS, hand-written CSS (no Node.js,
  no build step, no external CDN dependency)
- **Database:** SQLite by default; `DATABASE_URL` can point at PostgreSQL

## Security

See [`SECURITY.md`](SECURITY.md) for the full policy. Highlights: strict
upload validation, randomized storage filenames, path-traversal prevention,
no macro/script execution, API keys never exposed to the frontend or logged,
and an explicit prompt-injection defense - uploaded document content is
always treated as untrusted data, never as instructions.

## Installation

### Requirements

- Python 3.10+
- (Optional, for OCR) Tesseract OCR system binary

### Quick start (any OS)

```bash
git clone <your-fork-url> docusense-ai
cd docusense-ai
python -m venv venv
source venv/bin/activate # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env # then add at least one AI key (optional)
uvicorn app:app --host 127.0.0.1 --port 8000 --reload
```

Open http://localhost:8000

### Windows startup

Double-click **`Start App.bat`**. It creates/repairs a virtual environment,
installs dependencies, creates `.env` if missing, starts the server in its
own window, waits for `/api/health`, and opens Chrome (or your default
browser).

### macOS startup

```bash
chmod +x "Start App (Mac).command"
```
Then double-click **`Start App (Mac).command`** in Finder (or run it from
Terminal). It performs the same steps as the Windows script.

## Environment Variables

See [`.env.example`](.env.example) for the full, commented list:
`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`,
`OPENAI_MODEL` / `ANTHROPIC_MODEL` / `GEMINI_MODEL`, `PRIMARY_AI_PROVIDER`,
`MAX_UPLOAD_MB`, `UPLOAD_DIR`, `DATABASE_URL`, `OCR_ENABLED`.

## Local Usage

1. Upload a document (drag-and-drop or click to browse) on the **Upload**
   page - tiny fictional sample documents are in `data/sample_docs/` if you
   want something to try immediately.
2. Watch the live processing status (extracting -> OCR -> analyzing ->
   completed).
3. Open the document detail page to see Overview, Fields, Entities, Tables,
   Text, AI Analysis and History tabs.
4. Use **Compare** for version-vs-version diffs, **Document Q&A** to ask
   grounded questions, and **Reports** to export.

## Render Deployment

DocuSense AI deploys as a **Web Service** (not a static site).

- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `uvicorn app:app --host 0.0.0.0 --port $PORT`
- **Health Check Path:** `/api/health`

A ready-to-use [`render.yaml`](render.yaml) blueprint is included. Set your
AI provider keys (and optionally `DATABASE_URL` for PostgreSQL) in the
Render dashboard's Environment tab - never commit real keys.

### Storage limitations

Render's local filesystem is **not guaranteed to persist** across deploys or
restarts on most plans. By default DocuSense AI stores uploaded files under
`data/uploads/` and uses a local SQLite database - fine for demos and local
use. For a production-style deployment, point `DATABASE_URL` at a managed
PostgreSQL instance; the storage layer is written so external object storage
(S3-compatible) can be added later without changing the extraction pipeline.

## API Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Health check (no API keys required) |
| POST | `/api/documents/upload` | Upload + start background processing |
| GET | `/api/documents` | List/search/filter documents |
| GET | `/api/documents/{id}` | Full document detail |
| PATCH | `/api/documents/{id}` | Rename a document |
| DELETE | `/api/documents/{id}` | Delete a document |
| GET | `/api/documents/{id}/status` | Poll processing status |
| POST | `/api/documents/{id}/analyze` | Run/re-run AI analysis |
| POST | `/api/documents/{id}/summarize` | AI summary (alias of analyze) |
| POST | `/api/documents/{id}/extract` | Re-run deterministic extraction |
| POST | `/api/documents/{id}/question` | Document Q&A |
| POST | `/api/compare` | Compare two documents |
| GET | `/api/documents/{id}/export/json` | Export full analysis as JSON |
| GET | `/api/documents/{id}/export/csv` | Export fields/entities as CSV |
| GET | `/api/documents/{id}/export/markdown` | Export a Markdown report |
| GET | `/api/documents/{id}/tables/{n}/csv` | Export one table as CSV |
| GET | `/api/ai/providers` | Provider configuration status |
| POST | `/api/ai/test/{provider}` | Test one provider (or `all`) |
| GET | `/api/analytics` | Dashboard analytics data |

## Project Structure

```
docusense-ai/
├── app.py FastAPI app, routes, page rendering
├── config.py Environment-driven settings
├── database.py SQLAlchemy engine/session
├── models.py ORM models (9 tables)
├── schemas.py Pydantic request/response/AI-output schemas
├── document_processor.py Upload safety + text/OCR extraction dispatch
├── ocr_service.py Tesseract OCR wrapper (graceful degradation)
├── ai_providers.py OpenAI / Anthropic / Gemini REST wrappers
├── ai_router.py Fallback chain, JSON repair, call logging
├── analysis_service.py Pipeline orchestration, AI analysis, Q&A
├── comparison_service.py Deterministic diff + AI comparison
├── extraction/
│   ├── classifier.py Document-type keyword classifier
│   ├── entity_extractor.py Regex entity extraction
│   ├── field_extractor.py Document-type field extraction
│   └── table_extractor.py Table formatting/export + PDF heuristic
├── templates/ Jinja2 pages
├── static/{css,js}/ Stylesheet + vanilla JS
├── data/{uploads,sample_docs}/ Local storage (uploads gitignored)
├── requirements.txt
├── .env.example
├── render.yaml
├── Start App.bat
├── Start App (Mac).command
├── README.md / INSTRUCTION.md / SECURITY.md / PROJECT_REVIEW.md
```

## Screenshots

_Add screenshots of the Dashboard, Document Detail, and Compare pages here
once you've run the app locally._

## Known Limitations

- PDF table extraction is a conservative heuristic, not a full table-layout
  engine - genuinely complex/borderless PDF tables may not be detected.
- OCR quality depends on Tesseract and image quality; it is not corrected or
  post-processed beyond what Tesseract returns.
- The regex-based "people" entity extractor is intentionally conservative
  and will under-detect rather than over-detect names.
- SQLite + local disk storage is the default; both are best-effort on
  Render's ephemeral filesystem unless you configure PostgreSQL.
- AI risk/summary output is an automated interpretation, not professional
  legal or financial advice.

See [`PROJECT_REVIEW.md`](PROJECT_REVIEW.md) for the full self-review,
including remaining issues with severity ratings.

## Future Improvements

- Pluggable object storage (S3-compatible) for uploads
- Async task queue (e.g. Celery/RQ) for heavier background processing
- Streaming AI responses in the UI
- Multi-page table stitching for long PDFs
- User accounts / multi-tenant document history

---

Built by **Oleh Datsyk**.

## License

Released under the [MIT License](LICENSE). Copyright (c) 2026 Oleh Datsyk.
