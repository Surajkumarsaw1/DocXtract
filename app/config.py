import os

from dotenv import load_dotenv

load_dotenv()


class Config:
    DEFAULT_GEMINI_MODEL = os.environ.get("DEFAULT_GEMINI_MODEL", "gemini-3.5-flash-lite")
    # Tried in order when the job's model answers 503 UNAVAILABLE (overloaded).
    # Default: the other stable Flash-Lite model (same price tier), then a
    # stable Flash model (pricier, used only while the cheaper ones are busy).
    # 503s are per model and change minute to minute, so one fallback isn't
    # enough. Comma-separated; set to empty to disable fallback.
    GEMINI_FALLBACK_MODELS = [
        m.strip() for m in os.environ.get("GEMINI_FALLBACK_MODELS", "gemini-3.1-flash-lite,gemini-3.6-flash").split(",") if m.strip()
    ]
    GEMINI_RELAY_URL = os.environ.get("GEMINI_RELAY_URL", "").rstrip("/")
    GEMINI_RELAY_TOKEN = os.environ.get("GEMINI_RELAY_TOKEN", "")
    GEMINI_RELAY_TIMEOUT_SECONDS = int(os.environ.get("GEMINI_RELAY_TIMEOUT_SECONDS", "165"))

    DATABASE_URL = os.environ["DATABASE_URL"]
    REDIS_URL = os.environ["REDIS_URL"]

    # S3-compatible object storage. Works unchanged with Supabase Storage,
    # Cloudflare R2, or any other S3-compatible provider — swap the values,
    # not the code. See app/storage.py.
    STORAGE_ACCESS_KEY_ID = os.environ["STORAGE_ACCESS_KEY_ID"]
    STORAGE_SECRET_ACCESS_KEY = os.environ["STORAGE_SECRET_ACCESS_KEY"]
    STORAGE_BUCKET = os.environ.get("STORAGE_BUCKET", "doc-extraction-uploads")
    STORAGE_ENDPOINT = os.environ["STORAGE_ENDPOINT"]
    STORAGE_REGION = os.environ.get("STORAGE_REGION", "auto")

    MAX_JOB_ATTEMPTS = int(os.environ.get("MAX_JOB_ATTEMPTS", "3"))
    MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "10"))
    ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

    # Free-text example-output field is attacker-influenced (see
    # docs/reviews/security-review.md finding 2) — bound its length so a submitter can't
    # pad the prompt with an arbitrarily large injection payload.
    MAX_EXAMPLE_OUTPUT_CHARS = int(os.environ.get("MAX_EXAMPLE_OUTPUT_CHARS", "2000"))

    # Free-tier Gemini/Redis/DB quotas don't comfortably support large batches
    # in one request — keep this low by default, raise it once on a paid tier.
    MAX_BULK_FILES = int(os.environ.get("MAX_BULK_FILES", "10"))

    # A job whose status hasn't moved in this long is assumed to have been
    # dropped by whatever consumer (thread/cron/local worker) picked it up —
    # see app/reconcile.py. Comfortably longer than a normal Gemini call plus
    # RQ's own retry backoff (up to ~100s), short enough to catch real staleness.
    STALE_JOB_TIMEOUT_SECONDS = int(os.environ.get("STALE_JOB_TIMEOUT_SECONDS", "600"))

    # Above this, a Gemini quota/rate-limit error is treated as long-lived
    # (daily-scale quota) rather than a short transient rate limit — see
    # app/gemini_client.py's retry-delay classification.
    QUOTA_RETRY_DELAY_THRESHOLD_SECONDS = int(os.environ.get("QUOTA_RETRY_DELAY_THRESHOLD_SECONDS", "120"))

    # Jobs (and their uploaded/example images) older than this are deleted by
    # worker.py's cron cycle — bounds how long a leaked job_id/owner_token
    # stays useful and keeps DB/storage usage from growing unbounded.
    JOB_RETENTION_DAYS = int(os.environ.get("JOB_RETENTION_DAYS", "30"))

    # Per-IP request budget for the extraction endpoints — see app/api.py.
    RATE_LIMIT_EXTRACT = os.environ.get("RATE_LIMIT_EXTRACT", "20 per hour")

    # Disables the in-request background drain thread (app/background.py).
    # Integration tests call process_job directly against a mocked Gemini
    # client for deterministic assertions — the fast-path thread would
    # otherwise race those calls, dequeuing and processing the same job with
    # the real (unmocked) Gemini client from a background thread the test
    # doesn't control. Never set true in production.
    DISABLE_BACKGROUND_DRAIN = os.environ.get("DISABLE_BACKGROUND_DRAIN", "") == "1"
