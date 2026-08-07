import json
import logging
import os
import sys

# Fields we deliberately never log: result_json (contains raw document PII —
# names, amounts, vendor info), example_expected_output, image bytes, and raw
# file contents. Only log identifiers (job_id, image_key, model_name), status
# transitions, timings, and error class/message.


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
        }
        extra = getattr(record, "extra_fields", None)
        if extra:
            payload.update(extra)
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging() -> None:
    level = os.environ.get("LOG_LEVEL", "INFO").upper()
    root = logging.getLogger()
    if root.handlers:
        return  # already configured (e.g. reloader re-import)

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    root.setLevel(level)

    # Quiet noisy third-party libraries down to warnings.
    for noisy in ("botocore", "boto3", "urllib3", "google_genai"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)


def log(logger: logging.Logger, level: int, message: str, **fields) -> None:
    """Logs with structured extra fields, e.g. log(logger, logging.INFO,
    "job.done", job_id=str(job.id), status=job.status, duration_ms=120).
    Never pass result_json, example_expected_output, or raw file bytes here.
    """
    logger.log(level, message, extra={"extra_fields": fields})
