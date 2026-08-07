# Document Extraction Pipeline

Image → Gemini → structured JSON, for invoices and order slips. See
[document-extraction-pipeline-srs.md](document-extraction-pipeline-srs.md) for the full design.

Stack: Flask API + Flask/RQ worker, Postgres (Supabase), Redis (Upstash),
object storage (Supabase Storage, S3-compatible — see note below), Gemini
(Google AI Studio), Polars for tabular/CSV assembly, plain HTML/CSS
frontend. Everything runs on free tiers.

**Object storage note**: the SRS and original plan called for Cloudflare
R2 (10GB free, zero egress). R2 requires enabling billing on the Cloudflare
account before use, and Indian cards/PayPal are currently hitting a known
Cloudflare payment-processor issue with RBI-mandated 3D Secure (see
[Cloudflare Community reports](https://community.cloudflare.com/t/domain-renewal-card-payments-failing-while-using-indian-cards/333499)).
Using **Supabase Storage** instead for now — same Supabase project, no new
signup, also S3-compatible so `app/storage.py` needs zero code changes.
Swapping back to R2 once the payment issue clears is a **config-only
change**: update the `STORAGE_*` env vars (see `.env.example`, the R2
block is already there commented out).

**One deviation from the SRS**: no free host offers an always-on worker
process, so instead of a long-lived RQ worker blocking on `BRPOP`, the
worker runs in **burst mode** (drains the queue, exits) on a 5-minute
GitHub Actions cron (`.github/workflows/worker.yml`). Jobs process within
a few minutes rather than instantly — acceptable for MVP polling UX.

## 1. Provision free-tier services

1. **Supabase** — new project → Settings → Database → copy the **port 6543
   Supavisor transaction-mode pooler** connection string (not 5432). Then
   Storage → create a bucket (`doc-extraction-uploads`) → Project Settings
   → Storage → S3 Access Keys → generate a key pair for `STORAGE_*`.
2. **Upstash** — new Redis database → copy the `rediss://` TCP connection
   string (not the REST URL).
3. **Google AI Studio** — [aistudio.google.com/apikey](https://aistudio.google.com/apikey) → create API key. No card required.
4. *(Later)* **Cloudflare R2** — once billing/payment is sorted, create a
   bucket + API token and swap the `STORAGE_*` env vars per the commented
   block in `.env.example`.

## 2. Local setup

```
python -m venv .venv
.venv/Scripts/activate       # or source .venv/bin/activate on macOS/Linux
pip install -r requirements.txt
cp .env.example .env         # fill in the values from step 1
python init_db.py            # creates tables via SQLAlchemy ORM, seeds default model config
python wsgi.py                # runs the API + frontend on :5000
```

In a second terminal, to process jobs locally without waiting for the cron:

```
python worker.py             # burst mode: drains queue once, exits
```

## 3. Deploy

- **API**: push to Render as a free web service (`gunicorn wsgi:app`). It
  sleeps after 15 min idle — acceptable for MVP demo traffic.
- **Worker**: no deploy needed beyond the repo itself — GitHub Actions runs
  `worker.py` on schedule. Add the `.env.example` variables as repo
  **Secrets** (`GEMINI_API_KEY`, `DATABASE_URL`, `REDIS_URL`,
  `STORAGE_ACCESS_KEY_ID`, `STORAGE_SECRET_ACCESS_KEY`, `STORAGE_ENDPOINT`)
  and **Variables** (`DEFAULT_GEMINI_MODEL`, `STORAGE_BUCKET`,
  `STORAGE_REGION`) under repo Settings → Secrets and variables → Actions.
  Trigger a manual run via the Actions tab (`workflow_dispatch`) to test
  before waiting on the cron.

## 4. Notes

- Supabase free projects **pause after 7 days of inactivity** — the
  5-minute worker cron incidentally keeps it warm; if you stop the cron,
  ping the project manually before demoing.
- Gemini free-tier rate limits change over time and aren't published as
  static numbers anymore — check your actual limits at
  [aistudio.google.com/rate-limit](https://aistudio.google.com/rate-limit)
  rather than trusting any number written down elsewhere.
- Structured output uses `response_schema` (see `app/schemas.py`,
  `app/gemini_client.py`) rather than prompting for JSON — this is what
  gives close-to-guaranteed valid JSON per the SRS.
- **Verified working end-to-end** (2026-08-07): upload → Supabase Storage
  → Postgres job row → Upstash Redis/RQ → `worker.py` burst run → Gemini
  `gemini-3.5-flash-lite` → result. `gemini-2.5-flash-lite` returned a 404
  ("no longer available to new users") on a fresh API key even though it's
  still listed by the models API — if extraction 404s on your model name,
  check `aistudio.google.com/apikey` for which models your specific key
  can actually call, and update `DEFAULT_GEMINI_MODEL` / the seeded
  `model_configs` row accordingly.
- Supabase Storage's actual S3 endpoint host is
  `<project-ref>.storage.supabase.co` (not `<project-ref>.supabase.co`) —
  find the exact value on Storage → S3 → Connection in the dashboard.
- Supabase Storage's S3 gateway requires **path-style addressing**
  (`app/storage.py` sets `addressing_style: "path"` via `botocore.Config`)
  — boto3's virtual-hosted-style default breaks SigV4 signing against it.
- `worker.py` uses RQ's `SimpleWorker`, not the default `Worker` — the
  default forks a subprocess per job (`os.fork`), which doesn't exist on
  Windows. `SimpleWorker` runs jobs in-process instead; works the same on
  the GitHub Actions `ubuntu-latest` runner used in production.
- `app/csv_export.py` builds CSVs with **Polars**, not the stdlib `csv`
  module — result rows from different jobs (bulk export) or a job's own
  fields can have different/missing keys, and `pl.DataFrame(rows,
  infer_schema_length=None)` unions columns and fills gaps with nulls
  automatically. One edge case handled explicitly: an all-empty rows list
  (e.g. "no rows extracted") is a 0-width DataFrame, which Polars refuses
  to write to CSV — `rows_to_csv` substitutes a single placeholder row
  rather than letting that raise.
- **Structured logging** (`app/logging_config.py`): both the API (`wsgi.py`)
  and the burst worker (`worker.py`) emit JSON log lines to stdout at job
  lifecycle points (enqueued, processing, done, error). PII-safe by
  convention, not by scrubbing — log calls only ever pass `job_id`, status,
  model name, token counts, timing, and error type/message; the raw
  extraction result (`result_json`, which contains real document data like
  names and amounts) and the few-shot `example_expected_output` are never
  logged. See `data-pipeline-checklist.md` section 9 for the gaps (no
  automated redaction lint rule, no log aggregation/retention policy).
- **Minimal cleaning stage** (`app/cleaning.py`): applied in `app/tasks.py`
  right before a result is persisted. Recursively trims/collapses
  whitespace on every string field (including nested `line_items`/`rows`)
  and normalizes empty strings to `null`. Deliberately narrow — no date,
  currency, or cross-field normalization; see the checklist for the full
  list of what's still missing.
