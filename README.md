# Document Extraction Pipeline

Image → Gemini → structured JSON, for invoices and order slips. See
[docs/planning/document-extraction-pipeline-srs.md](docs/planning/document-extraction-pipeline-srs.md) for the full design.

Stack: Flask API + Flask/RQ worker, Postgres (Supabase), Redis (Upstash),
object storage (Supabase Storage, S3-compatible — see note below), a
stateless Python Gemini relay (Vercel), Gemini (Google AI Studio), Polars
for tabular/CSV assembly, plain HTML/CSS frontend. Everything runs on free
tiers.

**Object storage note**: the SRS and original plan called for Cloudflare
R2 (10GB free, zero egress). R2 requires enabling billing on the Cloudflare
account before use, and Indian cards/PayPal are currently hitting a known
Cloudflare payment-processor issue with RBI-mandated 3D Secure (see
[Cloudflare Community reports](https://community.cloudflare.com/t/domain-renewal-card-payments-failing-while-using-indian-cards/333499)).
Using **Supabase Storage** instead for now — same Supabase project, no new
signup, also S3-compatible so `app/storage.py` needs zero code changes.
Swapping back to R2 once the payment issue clears is a **config-only
change**: update the `STORAGE_*` env vars and Vercel's
`RELAY_ALLOWED_IMAGE_HOST` (see `.env.example`, the R2 block is already
there commented out).

**One deviation from the SRS**: no free host offers an always-on worker
process, so instead of a long-lived RQ worker blocking on `BRPOP`, the
worker runs in **burst mode** (drains the queue, exits) on a 5-minute
GitHub Actions cron (`.github/workflows/worker.yml`), plus an in-request
fast path (see below) that drains the queue immediately whenever the API
happens to be awake. Worst case (API asleep, fast path never fires) is
still bounded by the cron. See "In-request fast path" and "Stale-job
reconciliation" below for the full picture.

## 1. Provision free-tier services

1. **Supabase** — new project → Settings → Database → copy the **port 6543
   Supavisor transaction-mode pooler** connection string (not 5432). Then
   Storage → create a bucket (`doc-extraction-uploads`) → Project Settings
   → Storage → S3 Access Keys → generate a key pair for `STORAGE_*`.
2. **Upstash** — new Redis database → copy the `rediss://` TCP connection
   string (not the REST URL).
3. **Google AI Studio** — [aistudio.google.com/apikey](https://aistudio.google.com/apikey) → create API key. No card required.
4. **Vercel** — create a project from this repo and set its Root Directory
   to `gemini_relay`. Its `pyproject.toml` declares the
   `google-genai` dependency and `api.generate:handler` entrypoint required
   by Vercel's Python builder.
   The relay function is pinned to Mumbai, India
   (`bom1`). Add `GEMINI_API_KEY`, `RELAY_SHARED_SECRET` (a
   random secret shared only with the main backend), and
   `RELAY_ALLOWED_IMAGE_HOST` (the hostname from `STORAGE_ENDPOINT`, e.g.
   `<project-ref>.storage.supabase.co`) as environment variables. Deploy;
   the relay endpoint is `https://<deployment-domain>/api/generate`.
   Generate the shared secret locally with
   `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
5. *(Later)* **Cloudflare R2** — once billing/payment is sorted, create a
   bucket + API token and swap the `STORAGE_*` env vars per the commented
   block in `.env.example`.

The Render API and GitHub Actions worker use `GEMINI_RELAY_URL` (the
deployed `/api/generate` URL) and `GEMINI_RELAY_TOKEN` (the same value as
Vercel's `RELAY_SHARED_SECRET`). Keep `GEMINI_API_KEY` only in Vercel; it
does not belong in Render or GitHub Actions. The main backend signs
short-lived read-only URLs for uploaded images, and the relay fetches those
images directly before making a single Gemini call. It stores no jobs,
state, or retry schedule. RQ retries and quota-aware handling remain in the
main backend.

## 2. Local setup

```
python -m venv .venv
.venv/Scripts/activate       # or source .venv/bin/activate on macOS/Linux
pip install -r requirements.txt
cp .env.example .env         # fill in the values from step 1
alembic upgrade head         # creates/updates tables — see "Database migrations" below
python init_db.py            # seeds the default model config
python wsgi.py                # runs the API + frontend on :5000
```

In a second terminal, to process jobs locally without waiting for the cron:

```
python worker.py             # burst mode: drains queue once, exits
```

### Database migrations

Schema changes are managed by [Alembic](https://alembic.sqlalchemy.org/)
(`alembic/versions/`), not `Base.metadata.create_all()` — `create_all` only
creates tables that don't exist yet and never alters existing ones, which
isn't safe once a table has real data in it (this bit us once: the
`owner_token` column needed adding to an already-deployed `jobs` table).

```
alembic upgrade head              # apply all pending migrations
alembic revision --autogenerate -m "describe the change"   # after editing app/db.py
alembic downgrade -1              # roll back one migration
```

After editing a model in `app/db.py`, always generate the migration with
`--autogenerate` and **read the generated file** before committing — it
gets column adds/drops/renames right most of the time, but a `NOT NULL`
column added to a table that may already have rows needs a
`server_default` backfill value (see
`alembic/versions/020964ac3151_add_owner_token_to_jobs.py` for a worked
example), and Alembic can't know that on its own.

**Production**: `render.yaml` sets `preDeployCommand: alembic upgrade head`,
which runs automatically before each deploy — but pre-deploy commands only
run on **paid** Render web services; on the current free plan this field is
silently ignored. Until upgrading, run migrations manually against the
production database before pushing a schema-changing commit (e.g. from a
local shell with `DATABASE_URL` pointed at Supabase, or via Render's Shell
tab once available on a paid plan).

### Docker (matches Render's runtime — use for anything Linux/gunicorn-specific)

A native venv on Windows or macOS is fine for most iteration, but it **hides
Linux-only bugs**. Concrete example: RQ's `perform_job` installs a
`SIGALRM`-based per-job timeout by default whenever `signal.SIGALRM` exists
— true on Render's Linux runner, but Windows has no `SIGALRM`, so the same
code silently uses a different (thread-safe) code path there. A background-
thread bug (`ValueError: signal only works in main thread of the main
interpreter`) shipped to production and passed local testing cleanly for
exactly this reason — see `app/background.py`'s comments for the full story.

Use the Dockerfile (`python:3.12-slim`, same `gunicorn -k gthread` command
as `render.yaml`'s `startCommand`) to test anything that touches gunicorn
worker classes, threading, signal handling, or other OS-level behavior
before it ships:

```
docker build -t docxtract-test .
docker run -d --name docxtract-test --env-file .env -p 5001:5000 docxtract-test
docker logs -f docxtract-test        # structured JSON logs, same as production
docker stop docxtract-test && docker rm docxtract-test
```

Uses your real `.env` (via `--env-file`, never baked into the image — see
`.dockerignore`), so it talks to the same Supabase/Upstash/Gemini backends
as native local runs. Not a replacement for local iteration (slower build
cycle), but the right tool whenever the change under test could plausibly
behave differently on Linux than on your host OS.

## 3. Deploy

- **API**: push to Render as a free web service (`gunicorn wsgi:app`). It
  sleeps after 15 min idle — acceptable for MVP demo traffic.
- **Gemini relay**: deploy `gemini_relay/` as a separate Vercel project,
  using Python 3.12. Add `GEMINI_API_KEY`, `RELAY_SHARED_SECRET`, and
  `RELAY_ALLOWED_IMAGE_HOST` as Vercel environment variables. Its
  `api/generate.py` function has a 300-second platform maximum; its Gemini
  and image-fetch timeouts fit within the main worker's RQ job timeout.
- **Worker**: no deploy needed beyond the repo itself — GitHub Actions runs
  `worker.py` on schedule. Add the `.env.example` variables as repo
  **Secrets** (`GEMINI_RELAY_TOKEN`, `DATABASE_URL`, `REDIS_URL`,
  `STORAGE_ACCESS_KEY_ID`, `STORAGE_SECRET_ACCESS_KEY`, `STORAGE_ENDPOINT`)
  and **Variables** (`GEMINI_RELAY_URL`, `DEFAULT_GEMINI_MODEL`,
  `STORAGE_BUCKET`, `STORAGE_REGION`) under repo Settings → Secrets and
  variables → Actions.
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
  `app/gemini_client.py`, and `gemini_relay/api/generate.py`) rather than
  prompting for JSON — this is what gives close-to-guaranteed valid JSON per
  the SRS.
- **Verified working end-to-end before the relay split** (2026-08-07):
  upload → Supabase Storage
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
  logged. See `docs/planning/data-pipeline-checklist.md` section 9 for the gaps (no
  automated redaction lint rule, no log aggregation/retention policy).
- **Minimal cleaning stage** (`app/cleaning.py`): applied in `app/tasks.py`
  right before a result is persisted. Recursively trims/collapses
  whitespace on every string field (including nested `line_items`/`rows`)
  and normalizes empty strings to `null`. Deliberately narrow — no date,
  currency, or cross-field normalization; see the checklist for the full
  list of what's still missing.
- **In-request fast path** (`app/background.py`): after
  `POST /api/v1/extract(/bulk)` enqueues a job, the API also submits a queue
  drain to a small `ThreadPoolExecutor` in the same process — while Render
  happens to be awake, this finishes a job in seconds instead of waiting up
  to 5 minutes for the next cron tick. Requires gunicorn's `-k gthread`
  worker class (set in `render.yaml`'s `startCommand`) — `gthread` keeps the
  arbiter aware of threads spawned inside a worker process, unlike the
  default `sync` worker, where a background thread risks being silently
  orphaned if the worker process is recycled. Purely a latency optimization,
  not a replacement for the cron: submission is best-effort (wrapped in
  try/except, never affects the HTTP response), and the job is already
  safely in Redis/DB regardless, so cron/the local worker still process it
  if the thread never runs, dies, or Render is asleep.
  **Implementation note**: this drains via RQ's real dequeue mechanism
  (`Queue`/`Worker` internals, same as `worker.py`), but does *not* call
  `Worker.work(burst=True)` directly — that method unconditionally installs
  signal handlers, which raises `ValueError: signal only works in main
  thread of the main interpreter` when called from a non-main thread
  (confirmed by testing). `app/background.py` replicates `work()`'s
  burst-mode loop manually (`bootstrap()` + `dequeue_job_and_maintain_ttl()`
  + `execute_job()`) to avoid that call entirely.
- **Stale-job reconciliation** (`app/reconcile.py:requeue_stale_jobs`): a
  safety net independent of *why* a job stalled — a dead background thread,
  a killed process, a cron token issue, or a deliberate quota-exhaustion
  requeue (see below). Jobs stuck in `queued`/`processing` for longer than
  `STALE_JOB_TIMEOUT_SECONDS` (default 600s) get re-enqueued (if
  `attempts < MAX_JOB_ATTEMPTS`) or explicitly marked `failed` with a clear
  reason — never silent indefinite limbo. Runs at the top of every
  `worker.py` burst (so both the GitHub Actions cron and any local worker
  loop execute it for free) and opportunistically inline on the request path
  before the fast-path drain.
- **Quota/rate-limit-aware error handling** (`app/gemini_client.py`,
  `app/tasks.py`): a Gemini `429 RESOURCE_EXHAUSTED` is not automatically
  treated as a generic transient error. The response's
  `google.rpc.RetryInfo.retryDelay` (when present) and `QuotaFailure`
  `quotaId` (daily vs. per-minute) are inspected: a short delay
  (≤ `QUOTA_RETRY_DELAY_THRESHOLD_SECONDS`, default 120s) flows into RQ's
  existing `Retry(max=3, interval=[10,30,60])` unchanged, since that
  schedule already comfortably covers genuinely transient rate limits. A
  long delay, a daily-scale `quotaId`, or no `RetryInfo` at all (treated
  conservatively, since its absence gives no basis for assuming a fast
  recovery) raises `QuotaExhaustedError` instead — the job is requeued
  immediately without consuming an `attempts` slot, and the stale-job
  reconciliation sweep picks it up later on a cadence that actually matches
  quota recovery timescales, rather than burning through fast retries
  against a quota that won't reset for hours. The relay returns Google's
  error body unchanged, so this classification remains in the main backend;
  the relay makes one SDK call and does not retry.
