# Document Extraction Pipeline — Software Requirements & Design Spec

**Scope:** Image → Gemini wrapper → structured JSON, for invoices and order slips with varying layouts/languages. PDF support is a planned extension, not in scope for the initial build. Written to support a fast MVP build now, with a clear path to handling meaningful concurrent load later without a rewrite.

---

## 1. Goals & Non-Goals

**Goals**
- Accept an image (later: PDF), run it through a Gemini model, return structured data matching a schema.
- Model used per request is swappable via config, not hardcoded in business logic.
- Extraction schema (the fields to pull out) can be hardcoded initially, but is designed to move to a backend-driven definition later without changing the pipeline's shape.
- Handle a "decent" concurrent load out of the gate (see Section 2 for what that means concretely) without needing an architecture rewrite to get there — scaling further should mostly mean turning dials (more workers, more DB capacity), not redesigning components.
- Clean, minimal frontend and backend. No design flourishes.

**Non-Goals (for now)**
- PDF ingestion (planned; the pipeline is built so adding a "PDF → images" pre-step later doesn't touch the extraction core).
- Multi-tenant billing/budget enforcement (mentioned as a later add-on; config supports it structurally but it isn't built).
- Fine-tuned/custom-trained models — this uses off-the-shelf Gemini models via prompting + schema.

---

## 2. What "decent scale" means here

You mentioned wanting headroom toward ~100 requests/second eventually, without needing that on day one. Concretely:

- **MVP target:** tens of requests per minute, single worker process, synchronous-feeling UX. Enough for your own testing and a small pilot.
- **Near-term target (v1 production):** 10–50 requests/second sustained, via a queue + multiple worker processes. This is realistically gated by **Gemini's own API rate limits**, not by your infrastructure — see the callout below.
- **Longer-term (100 req/s+):** requires either (a) a paid Gemini tier with a raised rate-limit quota / enterprise agreement, or (b) fanning requests out across multiple API keys/projects, or (c) load-balancing across providers (Gemini + a fallback model). The architecture below supports all three without redesign — it's a config and ops change, not a code change.

**Rate-limit reality check (this is the actual bottleneck, not your servers):** Gemini API limits are enforced per Google Cloud project across requests/minute, tokens/minute, and requests/day, using a token-bucket algorithm — exceeding any one dimension returns an HTTP 429 regardless of the others having headroom. Multiple API keys under the same project share one quota pool; only separate projects get separate quotas. Paid Tier 1 (billing enabled) typically raises limits to roughly 150–300 requests/minute depending on model; Tier 2 (reached after ~$250 cumulative spend and account age) goes higher; enterprise tiers go higher still via a request-based increase. **Practically: design for 429s from day one — they are a normal response, not an error state — and plan your tier upgrade path alongside your traffic growth,** rather than assuming raw compute scaling gets you to 100 req/s on its own.

---

## 3. High-level architecture

```
                     ┌─────────────┐
   Client (browser) →│  Frontend    │
                     │  (upload UI) │
                     └──────┬──────┘
                            │ POST /extract (image)
                            ▼
                     ┌─────────────┐
                     │  API server  │──────► Postgres (jobs, results, model config)
                     │ (REST, thin) │
                     └──────┬──────┘
                            │ enqueue job
                            ▼
                     ┌─────────────┐
                     │ Redis queue  │
                     └──────┬──────┘
                            │ pop job
                            ▼
                 ┌────────────────────┐
                 │  Worker pool        │
                 │  (N processes)      │──────► Redis (cache: schema, model config, dedupe)
                 │  - fetch image      │
                 │  - build prompt     │
                 │  - call Gemini API  │──────► Gemini API (per configured model)
                 │  - validate JSON    │
                 │  - write result     │
                 └──────────┬──────────┘
                            ▼
                       Postgres (result row updated, status=done)
                            │
                            ▼
                Client polls GET /extract/{job_id} or receives webhook/SSE
```

**Why a queue instead of a synchronous request-response for extraction:** Gemini calls take anywhere from ~1–5 seconds for Flash-tier models up to longer for Pro-tier, and you'll be rate-limited by Google regardless of your own capacity. A synchronous HTTP handler holding a connection open per request doesn't survive real concurrency or 429 retries gracefully. Queue + worker pool lets you: absorb bursts, retry on 429/5xx with backoff without blocking the client, and scale workers independently from the API layer.

---

## 4. Components

### 4.1 API server (thin)
- **Responsibilities:** accept uploads, validate file type/size, write a `jobs` row, push to queue, expose status/result endpoints. No Gemini calls happen here.
- **Suggested stack:** FastAPI (Python) or Express/Fastify (Node) — either is fine; Python is a reasonable default if your extraction/prompt logic is also Python, for one shared language across API and workers.
- **Endpoints (MVP):**
  - `POST /api/v1/extract` — multipart upload, returns `{job_id, status: "queued"}`
  - `GET /api/v1/extract/{job_id}` — returns `{status, result?, error?}`
  - `GET /api/v1/models` — lists available model configs (for the frontend's model picker, if you expose one)
  - `POST /api/v1/models/{name}/activate` — (admin-only, later) switch the active default model

### 4.2 Queue: Redis (with a queue library, not raw Redis calls)
- Use a real queue library on top of Redis rather than hand-rolling `LPUSH`/`BRPOP` — you want built-in retry/backoff, dead-letter handling, and visibility.
  - Python: **Celery** (mature, heavier) or **RQ** (simpler, good fit for a small team) or **Arq** (async-native, pairs well with FastAPI).
  - Node: **BullMQ** (the standard choice).
- Job payload: `{job_id, image_url_or_key, model_name, schema_version}` — keep it small; the image itself lives in object storage (see 4.5), not in the queue payload.

### 4.3 Worker pool
- Pulls jobs, does the actual Gemini call. Stateless — scale horizontally by running more worker processes/containers.
- **Retry policy:** on HTTP 429 from Gemini, retry with exponential backoff (this is expected traffic shaping from Google, not a bug). On 5xx, retry a bounded number of times. On a schema-validation failure (model returned malformed JSON), retry once with a stricter prompt reminder, then mark the job `failed` for manual review rather than looping forever.
- **Structured output:** use Gemini's `response_schema` + `response_mime_type: application/json` configuration rather than just asking for JSON in the prompt text. Plain "please return JSON" prompting is only a soft hint and can produce malformed or trailing-character output on complex payloads; a real schema constrains the model's output at the API level and gives you close to guaranteed valid, typed JSON. This is the single highest-leverage reliability choice in the whole pipeline.

### 4.4 Model configuration layer (the "swappable model" piece you asked for)
Two layers, so you can start simple and grow into the second without migration pain:

1. **Environment variable** for the default model name, e.g. `DEFAULT_GEMINI_MODEL=gemini-3.5-flash-lite`. Read once at worker startup. This alone satisfies "easy to switch without touching code."
2. **`model_configs` table** (Postgres) for when you want per-document-type or per-tenant model selection, or a budget-aware router later:

```sql
CREATE TABLE model_configs (
    id            SERIAL PRIMARY KEY,
    name          TEXT UNIQUE NOT NULL,       -- e.g. 'gemini-3.5-flash-lite'
    provider      TEXT NOT NULL DEFAULT 'gemini',
    is_active     BOOLEAN NOT NULL DEFAULT true,
    is_default    BOOLEAN NOT NULL DEFAULT false,
    input_cost_per_1m   NUMERIC(10,4),        -- for future budget tracking
    output_cost_per_1m  NUMERIC(10,4),
    notes         TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
```
The worker resolves the model to use as: explicit request override → `model_configs` default → env var fallback. This gets you "change it in the database" now, with room to bolt on budget-based routing later without changing the resolution logic.

### 4.5 Storage
- **Object storage** (S3-compatible — S3, GCS, or R2) for the uploaded images. Don't store image bytes in Postgres.
- **Postgres** for everything structured: jobs, results, model configs, (later) schema definitions.

```sql
CREATE TABLE jobs (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    status        TEXT NOT NULL DEFAULT 'queued', -- queued | processing | done | failed
    image_key     TEXT NOT NULL,        -- object storage key
    model_name    TEXT NOT NULL,
    schema_name   TEXT NOT NULL DEFAULT 'default_invoice_v1',
    attempts      INT NOT NULL DEFAULT 0,
    error         TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE extraction_results (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id        UUID NOT NULL REFERENCES jobs(id),
    result_json   JSONB NOT NULL,
    model_used    TEXT NOT NULL,
    input_tokens  INT,
    output_tokens INT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_extraction_results_job_id ON extraction_results(job_id);
```
Storing token counts per result now costs nothing and gives you real cost data later instead of estimates.

### 4.6 Caching (Redis, separate from the queue's Redis use — or same instance, different DB index)
- **Cache the resolved model config and active schema** in Redis with a short TTL (e.g. 60s), so every worker isn't hitting Postgres per job for config that rarely changes.
- **Optional dedupe cache:** hash the uploaded image and check Redis before enqueueing — if the exact same image was processed recently, return the cached result instead of paying for another Gemini call. Worth adding if vendors ever resend the same document.
- Don't cache extraction *results* long-term as a substitute for the `extraction_results` table — Redis is for hot, short-lived data; Postgres is the source of truth.

### 4.7 Frontend
- Minimal: an upload form, a status view (polling `GET /extract/{job_id}` every ~2s is fine at this scale — no need for WebSockets/SSE until volume justifies it), and a results view showing the extracted JSON in a plain table.
- No component library theatrics needed — plain HTML/CSS or a lightweight React app with no design system is enough for internal tooling.

---

## 5. Data flow (step by step)

1. Client uploads image → API server streams it to object storage, creates a `jobs` row (`status=queued`), enqueues `{job_id}` to Redis.
2. API server responds immediately with `{job_id, status: queued}` — client polls from here.
3. A worker picks up the job, sets `status=processing`, fetches the image from object storage.
4. Worker resolves which model to use (request override → DB default → env fallback), builds the request: image + prompt + `response_schema`.
5. Worker calls the Gemini API. On 429, backs off and retries (this is normal, expected behavior under load, not a failure). On success, validates the returned JSON against the expected schema shape as a second safety check.
6. Worker writes a row to `extraction_results`, updates `jobs.status=done`.
7. Client's next poll sees `status=done` and fetches the result.

---

## 6. Non-functional requirements

| Concern | MVP approach | Growth path |
|---|---|---|
| Throughput | Single worker, small queue | Add worker replicas; horizontal, stateless |
| Gemini rate limits | Accept default free/Tier 1 limits, backoff on 429 | Upgrade billing tier; consider multi-project key rotation at real scale |
| Reliability | Retry with backoff, dead-letter after N attempts | Alerting on dead-letter queue depth |
| Observability | Structured logs (job id, model, latency, token counts) | Add metrics dashboard (requests/sec, error rate, p95 latency) once volume justifies it |
| Cost tracking | Token counts stored per result | Aggregate into a daily cost report once `model_configs` cost fields are populated |
| Security | API key(s) in environment/secrets manager, never in code or logs | Per-tenant API keys / auth if this becomes multi-user |

---

## 7. Environment variables (MVP)

```
# Vercel Gemini relay only
GEMINI_API_KEY=
RELAY_SHARED_SECRET=
RELAY_ALLOWED_IMAGE_HOST=

# Flask API and worker
GEMINI_RELAY_URL=
GEMINI_RELAY_TOKEN=
DEFAULT_GEMINI_MODEL=gemini-3.5-flash-lite
DATABASE_URL=postgres://...
REDIS_URL=redis://...
OBJECT_STORAGE_BUCKET=
OBJECT_STORAGE_ENDPOINT=       # if not using AWS S3 directly
MAX_JOB_ATTEMPTS=3
```

---

## 8. Build order (rapid MVP, in sequence)

1. Postgres schema (`jobs`, `extraction_results`, `model_configs`) + object storage bucket.
2. Worker: single-file script that pulls one job, calls Gemini with `response_schema`, writes result. Get this correct in isolation before wiring up the queue.
3. API server: upload endpoint + status endpoint + enqueue.
4. Wire worker to consume from the real queue (RQ/BullMQ), add retry/backoff.
5. Minimal frontend: upload + poll + display result table.
6. Add Redis caching for model config resolution.
7. Add dead-letter handling and basic structured logging.

Everything past step 5 is where "handles real load" comes from — steps 1–5 alone get you a working, demo-able pipeline fast, and nothing in them needs to be thrown away to add the rest.

---

## 9. Sources consulted for this document
- [Structured output — Gemini API, Google AI for Developers](https://ai.google.dev/gemini-api/docs/structured-output) — `response_schema` / `response_mime_type` behavior, schema-subset caveat.
- [Gemini API rate limits — Standard Compute](https://standardcompute.com/rate-limits/gemini) — tier structure, token-bucket enforcement, per-project (not per-key) quota pooling.
- General Gemini rate-limit tier figures (RPM/TPM/RPD by tier) cross-checked across multiple 2026 developer guides; treat exact numbers as directional and re-verify in your own AI Studio dashboard, since Google states these are account-specific and subject to change.
