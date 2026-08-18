# DocPipe

A document intelligence service. Upload a PDF, get OCR'd text back by job id.

This is the skeleton: the API surface, the database schema, the storage layer,
and the OCR pipeline, all working end to end. Processing is synchronous and
inline. No Docker, no Temporal, no background workers yet.

## What exists

Three endpoints, plus a health check:

| Method | Path                | Behaviour                                                       |
| ------ | ------------------- | --------------------------------------------------------------- |
| POST   | `/documents`        | Accepts a PDF upload, stores it, OCRs it, returns **202** + job id |
| GET    | `/jobs/{id}`        | Job status, page count, error, timestamps                        |
| GET    | `/jobs/{id}/result` | The concatenated OCR text; **409** if the job is not `completed`  |
| GET    | `/health`           | Liveness probe                                                   |

Interactive docs are at `/docs` when the server is running.

### The one thing to know about the 202

`POST /documents` returns 202 Accepted, but the OCR has *already finished* by
the time the response is written — the work runs inline, inside the request.
The 202 and the job-id indirection are there because that is the contract the
asynchronous version will keep. When the OCR moves to a worker, no client and
no table column has to change; only `app/pipeline.py` gets called from
somewhere else.

The practical consequence for now: uploads block for as long as OCR takes
(roughly half a second per page at 300 DPI), and a job comes back already
`completed` or `failed`. The `pending` and `processing` statuses are written to
the row during the request but a client will rarely observe them.

## Layout

```
app/
  main.py      FastAPI app and the three route handlers
  models.py    SQLAlchemy Job model + JobStatus enum
  schemas.py   Pydantic request/response models
  db.py        Engine, session factory, get_db dependency
  storage.py   Streams uploads to local disk, validates size and PDF header
  ocr.py       pypdf split -> pypdfium2 render -> Tesseract
  pipeline.py  process_job: runs OCR, records the outcome on the row
  config.py    Settings, read from environment / .env
scripts/
  init_db.py   Creates the schema (stands in for migrations)
tests/
  conftest.py         Test DB wiring, fixtures, OCR stubs
  pdf_factory.py      Builds valid multi-page PDFs in memory
  test_documents.py   POST /documents
  test_jobs.py        GET /jobs/{id} and /jobs/{id}/result
  test_ocr_pipeline.py Real pypdf + Tesseract end to end
```

## The `jobs` table

```
 id           uuid                     primary key
 status       job_status               not null, indexed
 filename     varchar(512)             not null
 storage_path varchar(1024)
 page_count   integer
 result_text  text
 error        text
 created_at   timestamptz              not null, default now()
 updated_at   timestamptz              not null, default now(), on update now()
```

`status` is a native Postgres enum: `pending | processing | completed | failed`.

Three columns beyond the ones originally specified, all load-bearing:
`result_text` holds the OCR output that `/jobs/{id}/result` serves, `filename`
keeps the client's original name, and `storage_path` points at the PDF on disk
so the job can be re-run without another upload.

## How OCR works

`pypdf` splits the uploaded PDF into single-page documents, as designed. It
cannot rasterize, though, and Tesseract only reads images — so each single-page
PDF goes through **pypdfium2** to become a PIL image at `OCR_DPI` (300 by
default), and that image goes to Tesseract via `pytesseract`. pypdfium2 ships
as a self-contained wheel, so Tesseract is the only system binary you need
installed; there is no poppler dependency.

Page texts are stripped and joined with a blank line, in page order.

Anything that goes wrong in this pipeline — encrypted PDF, corrupt file,
missing Tesseract binary — raises `OcrError`, which marks the job `failed` with
the message in `error`. It does not produce a 5xx: the upload was accepted, so
the failure belongs on the job, not on the HTTP response.

## Setup

Requires Python 3.12, PostgreSQL, and Tesseract.

```bash
brew install tesseract postgresql@17
brew services start postgresql@17

createdb docpipe
createdb docpipe_test          # the test suite needs its own database

python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

Copy `.env.example` to `.env` and adjust if your Postgres credentials differ
from the `docpipe:docpipe` default.

Create the schema, then run the server:

```bash
.venv/bin/python -m scripts.init_db
.venv/bin/python -m uvicorn app.main:app --reload
```

Try it:

```bash
curl -F "file=@invoice.pdf" localhost:8000/documents
# {"job_id":"bb8940be-...","status":"completed"}

curl localhost:8000/jobs/bb8940be-.../result
```

## Tests

```bash
.venv/bin/python -m pytest
```

19 tests, covering all three endpoints: happy paths, 404 on unknown ids, 409 on
a result that is not ready (both `failed` and mid-flight jobs), 400 on
non-PDF and empty uploads, 413 over the size limit, 422 on a malformed uuid,
and failed-OCR error recording.

The suite talks to a **real PostgreSQL database** — `docpipe_test` by default,
overridable with `TEST_DATABASE_URL`. `conftest.py` refuses to start unless
that database's name ends in `_test`, because it drops every table on the way
in and out. Each test runs inside a transaction that is rolled back afterwards,
with `join_transaction_mode="create_savepoint"` so the application's own
`commit()` calls still resolve correctly.

Most endpoint tests stub the OCR call — they are about HTTP contracts and
status transitions, not Tesseract's accuracy. `test_ocr_pipeline.py` exercises
the real binary and is skipped automatically if `tesseract` is not on PATH.
Test PDFs are assembled byte by byte in `pdf_factory.py`, so page count and
page text are known exactly.

Uploads during tests go to a temp directory, never to `storage/`.

## Known gaps

Deliberate, given the current scope:

- **No migrations.** `scripts/init_db.py` calls `create_all()`. Alembic before
  the schema changes in anger.
- **Synchronous processing.** A large PDF ties up a worker for the whole
  upload, and there is no timeout, retry, or cancellation. This is what Temporal
  is meant to fix.
- **Local disk only.** Files go to `STORAGE_DIR`; nothing cleans them up, and
  the layout assumes one machine.
- **No auth, no rate limiting, no request size limit at the proxy.** The
  `MAX_UPLOAD_BYTES` check happens while streaming, after the bytes arrive.
- **No text extraction fast path.** Every PDF is rasterized and OCR'd, even one
  that already has an embedded text layer. Checking for extractable text first
  would be a large, cheap win.
- **`page_count` is only set on success.** A job that fails mid-pipeline leaves
  it null.
