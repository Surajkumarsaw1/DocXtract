# DocXtract

**Turn photos of bills into clean, structured data.** Upload an invoice, receipt or handwritten register. You choose the fields you want, Gemini reads the image, and you get JSON back plus a CSV ready for a spreadsheet.

**Live demo:** https://docxtract-api-wh41.onrender.com/ (free hosting: the first load can take about a minute while the server wakes up)

<a href="https://docxtract-api-wh41.onrender.com/"><img src="docs/images/app-screenshot.png" alt="DocXtract extracting fields from a sample invoice into a table" width="100%"></a>

<p>
  <img src="app/static/samples/sample-tax-invoice.jpg" alt="Sample tax invoice" width="32%">
  <img src="app/static/samples/sample-receipt.jpg" alt="Sample cafe receipt" width="24%">
  <img src="app/static/samples/sample-freight-register.jpg" alt="Sample handwritten trip register" width="38%">
</p>

<sub>The sample bills are AI-generated and fictional. Any resemblance to real businesses is coincidental.</sub>

## What it does

- **Extracts the fields you ask for.** Type the fields (vendor, invoice number, line items, totals…), and the model returns them as schema-validated JSON.
- **Learns from one example.** You can attach an example image with its expected output to steer extraction on unusual layouts.
- **Exports CSVs** with one row per line item and columns grouped as bill details, item and bill totals. Bulk export covers many jobs at once.
- **Handles typed and handwritten documents:** GST invoices, thermal receipts and ruled-paper registers.

## Architecture

```
Browser ──► Flask API (Render) ──► Postgres (Supabase)   job rows, results
                 │                 Object storage         uploaded images
                 │                 Redis + RQ (Upstash)   job queue
                 ▼
         Worker (GitHub Actions cron + in-request fast path)
                 │  signed, short-lived image URL
                 ▼
         Gemini relay (Vercel, Mumbai) ──► Gemini API
```

- **Asynchronous by design.** Uploads return a job ID straight away, and a queue worker does the slow model call.
- **Runs entirely on free tiers.** No free host offers an always-on worker, so the worker runs in burst mode on a 5-minute GitHub Actions cron. While the API is awake, an in-process fast path also drains the queue, so jobs usually finish in seconds.
- **The Gemini key lives in one place.** A small stateless relay on Vercel holds the API key. The main backend sends it a shared secret and a short-lived signed URL for the image, and nothing else.

## Engineering highlights

- **Reliability**
  - Retries with backoff for errors that tend to clear up on their own.
  - Quota-aware handling of Gemini `429` errors: it reads `RetryInfo` and `QuotaFailure`, so daily-quota exhaustion isn't hammered with fast retries.
  - Automatic fallback to other models on `503 overloaded`.
  - A stale-job reconciler, so no job is left stuck.
- **Security**, from a self-run [security review](docs/reviews/security-review.md) whose findings were then fixed:
  - per-job owner tokens to close an IDOR
  - an allowlist for model overrides
  - rate limiting
  - real image validation instead of trusting extensions
  - CSV formula-injection guarding
  - prompt-injection hardening that treats document text strictly as data
- **Data handling**
  - Structured JSON logs that never contain extracted document data.
  - Polars-based CSV assembly that copes with uneven fields.
  - A light cleaning stage before results are saved.
- **Engineering practice**
  - Alembic migrations.
  - Docker images that match the production runtime.
  - Unit, integration and end-to-end tests with pytest.

## Tech stack

Python · Flask · RQ · PostgreSQL (SQLAlchemy, Alembic) · Redis · S3-compatible storage (boto3) · Google Gemini (structured output) · Polars · Docker · GitHub Actions · Render · Vercel · HTML/CSS/JS

## API

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/api/v1/extract` | Upload one document and start a job |
| `POST` | `/api/v1/extract/bulk` | Upload several documents |
| `GET` | `/api/v1/extract/<job_id>` | Job status and result (needs the job's owner token) |
| `GET` | `/api/v1/extract/<job_id>/csv` | Result as CSV |
| `GET` | `/api/v1/extract/csv` | Bulk CSV across jobs |
| `GET` | `/api/v1/models` | Available models |

## Run it yourself

Setup, deployment and operational notes, including the free-tier workarounds and the bugs that shaped them, are in **[docs/setup.md](docs/setup.md)**.

Quick start:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env      # fill in Supabase, Upstash and relay values
alembic upgrade head && python init_db.py
python wsgi.py            # API + frontend on :5000
python worker.py          # in a second terminal: process queued jobs
```

## Design docs

- [Software requirements spec](docs/planning/document-extraction-pipeline-srs.md)
- [Cost comparison of extraction approaches](docs/planning/document-extraction-cost-comparison.md)
- [Data pipeline checklist](docs/planning/data-pipeline-checklist.md)
- [Security review](docs/reviews/security-review.md)

---

Built by [Suraj Kumar Saw](https://github.com/Surajkumarsaw1).
