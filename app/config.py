import os

from dotenv import load_dotenv

load_dotenv()


class Config:
    GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
    DEFAULT_GEMINI_MODEL = os.environ.get("DEFAULT_GEMINI_MODEL", "gemini-3.5-flash-lite")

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
