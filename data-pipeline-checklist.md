# Data Pipeline Checklist — Document Extraction

Audited against the actual code as of this commit. ✅ = implemented and verified working. ☐ = not implemented — the gap is real, not aspirational.

---

## 1. Extract raw data

- ✅ Image → Gemini `response_schema` → structured JSON (`app/gemini_client.py:extract`). Schema-constrained at the API level, not prompt-only — this is what makes the *shape* of the output reliable.
- ✅ Two result shapes normalized to one row-oriented form before export (`app/csv_export.py:result_to_rows`) — handles both the fixed invoice schema (`line_items` nested list) and the dynamic custom-fields schema (`{"rows": [...]}`).
- ☐ **Raw extraction is never persisted separately from the "final" result.** `ExtractionResult.result_json` (`app/db.py`) *is* Gemini's raw output — there's no raw/cleaned distinction in storage. If cleaning is added (items below), decide now whether to overwrite `result_json` in place or add a second column/table for the cleaned version. Overwriting loses the ability to re-clean with improved logic later without re-calling Gemini.

## 2. Clean the data

- ✅ **Minimal cleaning step added** (`app/cleaning.py:clean_result`, applied in `app/tasks.py` before the result is persisted): recursively trims/collapses whitespace on every string field (including nested `line_items`/`rows`) and normalizes empty strings to `null`. Deliberately narrow — see below for what's still missing.
- ☐ No validation that extracted values are *plausible* (e.g. a `total` field containing text, a `date` field containing a vehicle number — swapped-column errors like the LTC freight-challan case are silently accepted as-is).
- ☐ No dedup step for bulk uploads — if the same document is uploaded twice, both produce a full row in the CSV with no detection.

## 3. Handle missing values

- ⚠️ **Partial, accidental, not deliberate.** Missing fields become Pydantic `None` → JSON `null` → empty CSV cell. This works, but it's a byproduct of the schema's `Optional` fields, not a designed "missing value" policy — there's no distinction between "field genuinely absent from the document" (correct null) and "Gemini failed to find something that's actually there" (should be flagged, not silently nulled).
- ☐ No confidence signal per field. Gemini's `response_schema` guarantees valid JSON *shape*, not correctness — a `null` and a wrong-but-present value look identical downstream; there's no way to tell "field not found" from "field found but potentially unreliable."
- ☐ No handling for a wholly empty extraction (all fields null / zero rows) beyond the CSV export's one placeholder-row fallback (`app/csv_export.py:rows_to_csv`) — that's a CSV-shape fix, not a data-quality signal surfaced to the user.

## 4. Standardize formats

- ☐ **No format standardization anywhere.** Confirmed in the real freight-challan test: dates came back as `"9/12/21"` (D/M/YY, ambiguous without knowing the source locale) with no normalization to ISO-8601 or any fixed format.
- ☐ Numeric fields (`total`, `weight`, `rate`, `subtotal`) are typed `float` in the fixed schema but `str` in the dynamic custom-fields schema (`app/schemas.py:build_custom_table_schema` — deliberately, since field types are unknown at schema-build time) — so a bulk CSV mixing both schema types can have the same *semantic* column (e.g. "total") typed inconsistently across rows.
- ☐ No currency normalization (symbol vs. code vs. bare number) — the fixed schema has a `currency` field but nothing enforces it's actually populated or in a consistent format (ISO 4217 vs. symbol vs. free text).
- ☐ No whitespace/casing normalization on string fields (vendor names, descriptions) — `"MD Mobin"` vs `"M A Mobin"` in the real test output are plausibly the same entity, read two different ways by Gemini across rows in a single document, and nothing catches or reconciles that.
- ✅ **Column/field order consistency fixed.** Confirmed via a real Docker (Linux) test that Gemini's `response_schema`-constrained output does not preserve field emission order — a custom-fields job with input order `sl, date, vehicle_no, ...` came back from Gemini alphabetically sorted (`ac, balance, cash, ...`). `app/schemas.py:get_field_order` now returns the canonical order (user's input for custom fields, fixed schema's declared order otherwise), threaded through the API response (`field_order`), CSV export (`app/csv_export.py:result_to_rows`), and the frontend table renderer (`app/static/app.js`) — none of them trust the raw result's own key/JSON order anymore.

## 5. Fixing invalid values

- ☐ Not implemented. No re-ask/self-correction pass — if Gemini returns a syntactically valid but semantically wrong value (e.g. `total_amount: 16700` when the sum of `line_items.total` doesn't match), nothing detects or flags the mismatch. The SRS's own worker retry logic (`app/tasks.py`) only fires on *exceptions* (429/5xx/schema-validation failure at the API level) — a successfully-returned-but-wrong value never triggers a retry.
- ☐ No cross-field consistency checks (e.g. `subtotal + tax == total_amount`, `weight * rate ≈ total`) that would catch the kind of column-mismatch error already observed in testing (see the earlier LTC freight-challan session, where doc-level and per-row fields were initially conflated).

## 6. Handling nulls

- Same gap as "Handle missing values" above — see that section. Restating narrowly: there is no explicit null-handling *policy* (e.g. "leave null," "impute from document context," "flag for manual review") — it's implicit and uniform (always leave null) because that's simply what happens when a Pydantic optional field isn't filled.

## 7. Correcting formats

- ☐ Same gap as "Standardize formats" above. No post-extraction normalization pass exists at all — this and "Standardize formats" are effectively one missing pipeline stage, not two.

## 8. Standardizing data

- ☐ Duplicate of item 4 in your list — tracked once above under "Standardize formats" to avoid double-counting the same missing stage.

## 9. Logging & PII

- ✅ **Structured logging added** (`app/logging_config.py`): JSON-formatted log lines to stdout, wired into `wsgi.py` (API process) and `worker.py` (burst worker), used at job lifecycle points in `app/api.py` and `app/tasks.py` (`extract.enqueued`, `job.processing`, `job.done`, `job.error`, etc.).
- ✅ **PII-safe by design, not by scrubbing** — log calls only ever pass identifiers (`job_id`), status, model name, token counts, timing, and `error_type`/exception message. `result_json` (raw extracted document data — names, amounts, vendor info), `example_expected_output`, and raw file/image bytes are never passed to a log call anywhere in the codebase. This is enforced by convention (see the docstring in `app/logging_config.py` and `app/tasks.py`), not by an automated redaction filter — if a future log call is added carelessly (e.g. `log(..., result=job_result)`), nothing currently stops it from leaking PII into logs. Worth a lint rule or code-review checklist item if this grows.
- ☐ No log aggregation/retention policy — logs currently just go to stdout (captured by Render/GitHub Actions run logs respectively). No structured log shipping to a queryable store, no retention/rotation policy stated.

---

## Non-functional checks

### Fast

- ✅ Structured output via `response_schema` avoids the retry-on-malformed-JSON cost that plain-text-JSON prompting would incur (SRS's own stated rationale, `app/gemini_client.py`).
- ✅ Redis-cached model-config resolution (`app/model_resolver.py`, 60s TTL) avoids a Postgres round-trip per job for config that rarely changes.
- ⚠️ **Better than before, still not instant.** Worker runs in **burst mode** on a 5-minute GitHub Actions cron (`.github/workflows/worker.yml`) as the floor, but `POST /api/v1/extract(/bulk)` now also triggers an in-request background-thread drain (`app/background.py`) that finishes a job in seconds *while Render happens to be awake* (verified in local testing: ~3-4s from submit to `done`, isolated from the local scheduled-task worker to confirm it was actually this code path and not a different consumer). Worst case — Render asleep, thread never fires — is still bounded by the 5-minute cron, unchanged from before.
- ☐ No caching of repeated identical uploads (SRS Section 4.6 mentions this as "worth adding if vendors ever resend the same document" — not built).

### Reliable

- ✅ RQ `Retry(max=3, interval=[10, 30, 60])` on the Gemini call, set at enqueue time (`app/api.py:_enqueue`) — handles 429/5xx with backoff per the SRS's stated design.
- ✅ `job.status` correctly reflects terminal failure only after retries are exhausted (`app/tasks.py` checks `rq_job.retries_left`), not on the first transient error — confirmed in testing (the earlier "stuck at queued" investigation, which turned out to be a real empty-image bug, not a reliability gap in the retry logic itself).
- ✅ **Found and fixed one real reliability bug** during testing: bulk uploads sharing one example image re-read the same `FileStorage` stream per job, silently producing a 0-byte image on the 2nd+ job (`app/api.py:_upload_shared_example`, fixed to upload once and reuse the key).
- ✅ **Stale-job reconciliation** (`app/reconcile.py:requeue_stale_jobs`) closes the one real "job lost forever" gap: a job that never starts (thread died mid-dequeue, worker process killed, etc.) doesn't trigger RQ's retry logic at all, since retries only fire when `process_job` itself raises. The sweep instead detects any `queued`/`processing` job whose `updated_at` is older than `STALE_JOB_TIMEOUT_SECONDS` (default 600s) and either requeues it or marks it explicitly `failed` — runs every `worker.py` burst (cron + local worker) and inline on the request path.
- ✅ **Quota-exhaustion-aware retry classification** (`app/gemini_client.py`, `app/tasks.py`): a 429 is no longer treated identically regardless of cause. `google.rpc.RetryInfo.retryDelay` and the `QuotaFailure.quotaId` (daily vs. per-minute) are inspected; short/transient rate limits still use RQ's fast `[10,30,60]` backoff, but long-lived/daily quota exhaustion raises `QuotaExhaustedError`, requeues without burning an `attempts` slot, and defers to the reconciliation sweep's slower cadence instead — verified against the installed SDK's actual (non-default-retrying) behavior, not assumed.
- ✅ **In-request fast-path thread correctness verified, not assumed**: initial implementation called `rq.Worker.work(burst=True)` inside a `ThreadPoolExecutor` thread, which raised `ValueError: signal only works in main thread of the main interpreter` (RQ's `work()` unconditionally installs signal handlers). Caught via direct testing before shipping — fixed by replicating the burst-mode dequeue loop manually (`bootstrap()` + `dequeue_job_and_maintain_ttl()` + `execute_job()`), which avoids touching signal handling entirely. Re-tested in isolation (local scheduled-task worker stopped) to confirm the fix actually works, not just that it stopped erroring.
- ☐ No dead-letter alerting — the SRS's own growth-path table (Section 6) calls out "alerting on dead-letter queue depth" as a later addition; there's currently no visibility into failed jobs beyond querying `jobs.status = 'failed'` directly.
- ✅ No idempotency guard is *needed* against double-processing from the fast-path thread + cron/local-worker running concurrently — both consumers dequeue through RQ's own locking mechanism (`Queue`/`Worker` internals), so whichever claims a job first wins and the other sees it already gone. Verified this holds by design (same dequeue path for all three consumers), not just assumed.

### Scalable

- ✅ Worker is stateless and horizontally scalable in principle (SRS's stated design) — burst-mode `SimpleWorker` runs are independent, no shared in-process state.
- ⚠️ **Bulk upload is capped at `MAX_BULK_FILES` (default 10, `app/config.py`) specifically because free-tier Gemini/Redis/DB quotas don't support more** — this is a real, documented ceiling, not headroom being left on the table by choice.
- ☐ No fan-out across multiple Gemini API keys/projects (SRS Section 2's "longer-term 100 req/s" path) — single API key, single quota pool.
- ☐ CSV export loads all rows into memory as a `pl.DataFrame` in one call (`app/csv_export.py:rows_to_csv`) — fine at current bulk-10 scale, would need streaming/chunking if `MAX_BULK_FILES` or per-document row counts grow substantially.
