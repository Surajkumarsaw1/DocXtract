"""In-request fast path: drain the RQ queue immediately, in a background
thread, on the same warm Render instance — instead of waiting for the next
GitHub Actions cron tick (up to 5 min) or the local scheduled task.

Deliberately drains via RQ's real dequeue (same underlying mechanism as
worker.py's SimpleWorker.work(burst=True), see _run below for why it's not
a literal call to work()) rather than calling process_job directly — calling
it directly would bypass RQ's own dequeue/locking, letting this thread and a
concurrent cron/local-worker tick both grab and process the same job. Going
through RQ's real dequeue means whichever consumer claims the job first
wins, same guarantee RQ already gives between cron and the local worker.

Bounded pool, not raw unmanaged threads, so a burst of bulk uploads can't
spawn unbounded OS threads (in practice only one submission needs to run at
a time, since a single burst drains the whole queue, but a bound is cheap
insurance against a stuck previous run overlapping a new submission).
Submission is best-effort: the job is already safely in Redis/DB via RQ
regardless, so cron/local-worker still process it if the executor is
backlogged, the thread dies, or submission itself fails. Requires gunicorn's
`-k gthread` worker class (see render.yaml) — with the default `sync`
worker, a background thread risks being silently orphaned if gunicorn
recycles the worker process that spawned it.
"""

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from app.config import Config
from app.logging_config import get_logger, log

logger = get_logger("background")

_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="job-fast-path")

# Keep waiting for a scheduled retry only if it is due within this long.
# RQ backoffs here are at most 60 s (Retry(interval=[10, 30, 60])), so every
# retry of an active job qualifies; a retry parked further out is left to the
# cron worker / reconcile.py. No overall time cap: a slow attempt (the relay
# timeout is 165 s) would exhaust one and strand the job again. The loop
# still ends, because every job has a finite number of retries.
RETRY_WAIT_LIMIT_SECONDS = 120
# Poll interval while waiting: short enough that a retry starts within a few
# seconds of becoming due, long enough to keep Redis traffic negligible.
RETRY_POLL_SECONDS = 3
# Only one drain thread waits for retries; the other pool thread stays free
# to serve new submissions immediately.
_retry_waiter = threading.Lock()


def trigger_drain() -> None:
    if Config.DISABLE_BACKGROUND_DRAIN:
        return
    try:
        _executor.submit(_run)
    except RuntimeError as exc:
        # Executor rejected the submission (e.g. shutting down) — not fatal,
        # the job stays safely queued for cron/local-worker to pick up.
        log(logger, logging.WARNING, "background.submit_failed", error_type=type(exc).__name__)


def _run() -> None:
    # Imported lazily to avoid import-order issues at module load time and
    # to keep this module's only-if-needed dependency (rq.SimpleWorker) out
    # of api.py's own import graph.
    from rq import SimpleWorker
    from rq.timeouts import TimerDeathPenalty

    from app.queue import enqueue_due_retries, redis_conn, seconds_until_next_retry

    try:
        # death_penalty_class=TimerDeathPenalty is required, not optional:
        # RQ's default (UnixSignalDeathPenalty, picked automatically whenever
        # signal.SIGALRM exists — true on Render's Linux runner, but NOT on
        # Windows, which is why local testing didn't catch this) installs a
        # SIGALRM handler inside perform_job's per-job timeout on every
        # single job, not just once at worker startup. That raises the same
        # "signal only works in main thread" ValueError as work()'s own
        # signal handlers (see the note below) — confirmed in production
        # (Render logs) after local-only testing missed it, since Windows
        # has no SIGALRM and silently uses TimerDeathPenalty already.
        # TimerDeathPenalty uses threading.Timer instead, which works
        # correctly from any thread.
        # death_penalty_class is a class attribute, not a constructor
        # parameter (confirmed against SimpleWorker.__init__'s actual
        # signature) — set it on the instance after construction.
        worker = SimpleWorker(["extraction"], connection=redis_conn)
        worker.death_penalty_class = TimerDeathPenalty
        # Deliberately not worker.work(burst=True): that method unconditionally
        # calls _install_signal_handlers(), which raises ValueError outside the
        # main thread ("signal only works in main thread of the main
        # interpreter") — confirmed by testing this exact call inside a
        # ThreadPoolExecutor worker thread. bootstrap() + a manual burst loop
        # replicate work()'s burst-mode behavior (see rq's Worker.work source)
        # without touching signal handling at all.
        worker.bootstrap()
        _drain(worker)

        # A job that raised is now parked as a scheduled retry, which nothing
        # local would ever re-enqueue (see enqueue_due_retries). Stay around
        # until those retries are due and run them, so a failure surfaces to
        # the user within minutes instead of hanging as "queued".
        if _retry_waiter.acquire(blocking=False):
            try:
                while True:
                    wait = seconds_until_next_retry()
                    if wait is None or wait > RETRY_WAIT_LIMIT_SECONDS:
                        break
                    time.sleep(min(wait, RETRY_POLL_SECONDS))
                    if enqueue_due_retries():
                        _drain(worker)
            finally:
                _retry_waiter.release()
    except Exception as exc:
        # Individual job failures are already handled/logged inside
        # process_job itself; this only catches something going wrong in the
        # worker/dequeue machinery itself.
        log(logger, logging.ERROR, "background.drain_failed", error_type=type(exc).__name__)


def _drain(worker) -> None:
    """Burst-mode loop: run everything currently queued, then return."""
    from app.queue import enqueue_due_retries

    while True:
        enqueue_due_retries()
        result = worker.dequeue_job_and_maintain_ttl(None, None)
        if result is None:
            return
        job, queue = result
        worker.execute_job(job, queue)
        worker.heartbeat()
