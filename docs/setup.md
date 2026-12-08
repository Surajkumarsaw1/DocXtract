# DocXtract: local setup

Image → Gemini → structured JSON and CSV, for invoices, receipts and registers. See
[planning/document-extraction-pipeline-srs.md](planning/document-extraction-pipeline-srs.md) for the design.

Stack: Flask API, RQ worker, PostgreSQL, Redis, S3-compatible object storage, a small
model relay service, Google Gemini, Polars, plain HTML/CSS/JS frontend.

## What you need

- Python 3.12
- A PostgreSQL database
- A Redis instance
- An S3-compatible storage bucket
- A Gemini API key (from Google AI Studio), used by the relay in `gemini_relay/`

Copy `.env.example` to `.env` and fill in your own values.

## Run it

```
python -m venv .venv
.venv/Scripts/activate       # or source .venv/bin/activate on macOS/Linux
pip install -r requirements.txt
cp .env.example .env
alembic upgrade head         # create/update tables
python init_db.py            # seed the default model config
python wsgi.py               # API + frontend on :5000
```

In a second terminal, process queued jobs:

```
python worker.py             # burst mode: drains the queue once, then exits
```

## Tests

```
./run_tests.sh               # or run_tests.ps1 on Windows
```

## Database migrations

Schema changes are managed by [Alembic](https://alembic.sqlalchemy.org/) (`alembic/versions/`),
not `Base.metadata.create_all()`, which never alters existing tables.

```
alembic upgrade head
alembic revision --autogenerate -m "describe the change"   # after editing app/db.py
alembic downgrade -1
```

Always read a generated migration before committing. A `NOT NULL` column added to a table
that already has rows needs a `server_default` backfill
(see `alembic/versions/020964ac3151_add_owner_token_to_jobs.py`).

## Docker

A native venv on Windows or macOS hides Linux-only behaviour. For example, RQ installs a
`SIGALRM`-based job timeout on Linux but not on Windows, and a background-thread bug once
passed local tests for exactly that reason (see `app/background.py`). Use the Dockerfile to
test anything involving gunicorn worker classes, threads or signals:

```
docker build -t docxtract-test .
docker run -d --name docxtract-test --env-file .env -p 5001:5000 docxtract-test
docker logs -f docxtract-test
docker stop docxtract-test && docker rm docxtract-test
```

`.env` is passed at runtime and never baked into the image (see `.dockerignore`).

## How it works

- **Queue and worker.** Uploads return a job ID straight away. The worker runs in burst mode
  (drain the queue, exit) on a schedule, and while the API is awake an in-process fast path
  (`app/background.py`) drains the queue too, so jobs usually finish in seconds. The fast path
  replicates RQ's burst loop by hand because `Worker.work()` installs signal handlers, which
  fails outside the main thread. It needs gunicorn's `-k gthread` worker class.
- **Stale-job reconciliation** (`app/reconcile.py`). Jobs stuck in `queued` or `processing`
  past a timeout are re-enqueued or marked `failed` with a reason, so nothing sits in limbo.
- **Quota-aware retries** (`app/gemini_client.py`, `app/tasks.py`). A Gemini `429` is
  classified using `RetryInfo` and `QuotaFailure`: short delays use the normal RQ retry
  schedule, while daily-quota exhaustion requeues the job for later instead of burning fast
  retries.
- **Structured output.** Extraction uses `response_schema` (`app/schemas.py`) rather than
  asking for JSON in the prompt.
- **CSV assembly** (`app/csv_export.py`) uses Polars so rows with different or missing keys
  line up, with an explicit case for "no rows extracted".
- **Cleaning** (`app/cleaning.py`) trims whitespace and turns empty strings into `null` before
  results are saved.
- **Logging** (`app/logging_config.py`) emits JSON lines at each job stage. Logs carry job
  IDs, status, model, token counts and timing, never extracted document data.
- `worker.py` uses RQ's `SimpleWorker`, which runs jobs in-process, so it works on Windows too.
