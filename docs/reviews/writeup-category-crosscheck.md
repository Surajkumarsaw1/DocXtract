# PortSwigger Writeup Category Cross-Check

Second pass: for each of the 24 PortSwigger Web Security Academy vulnerability
categories in the writeup collection (`writeup/` in the reviewer's pentest
workspace), checked whether the underlying vulnerability *class* (not the
specific lab) is present in this codebase. This is not a re-statement of
`security-review.md` — it only records **new** matches found by walking the
category list systematically, plus explicit "not applicable" notes for
categories that don't apply to this app's architecture, so the coverage is
traceable.

Two of the seven `security-review.md` findings are also instances of
categories below (IDOR → Access control; file upload → File upload); they're
cross-referenced, not duplicated.

---

## Matches found

### Access control vulnerabilities — MATCH (see `security-review.md` #1)

The IDOR pattern from `writeup/Access control vulnerabilities/09-insecure-direct-object-references.md`
and the "user ID controlled by request parameter" family (labs 5-8) map
directly onto `GET /api/v1/extract/<job_id>` and `/csv`: a client-supplied
identifier determines which resource is returned, with **no server-side
ownership check** at all — not even the flawed variants the writeup category
covers (client-trusted role, HTTP-method-scoped checks, `Referer`-based
checks). This app doesn't have partial protection to bypass; it has none.
See `security-review.md` Finding 1 for full detail and fix.

### File upload vulnerabilities — PARTIAL MATCH (see `security-review.md` #5)

The category's core lesson — "validate uploaded files by genuine content
inspection... never by client-supplied Content-Type or filename/extension
alone" — is exactly the gap in `app/api.py:24-25` (`_allowed_file` checks
only the filename's extension string). The app doesn't share the labs'
*exact* impact (no PHP execution path exists here — Supabase Storage isn't
configured to execute uploaded content, and there's no `/files/avatars/`-style
served directory), so this isn't RCE-via-upload. But the root cause the
category teaches — trusting extension/Content-Type over content — is present.
See `security-review.md` Finding 5.

Two techniques from that category are worth flagging as *not yet tested* here
(not confirmed vulnerable, but not ruled out either — would need to actually
attempt against the deployed Supabase Storage bucket to confirm):

- **Path traversal via filename** (`writeup/File upload/03-...path-traversal.md`):
  `_upload_and_validate` (`app/api.py:39-50`) never uses the client's
  filename to build the storage key — `upload_image` (`app/storage.py:20-23`)
  always generates `f"uploads/{uuid.uuid4()}.{extension}"`, discarding the
  original filename entirely except for its extension. This specific bypass
  is **not applicable** — there's no user-controlled path segment to
  traverse with.
- **Polyglot file upload** (`writeup/File upload/06-...polyglot-web-shell-upload.md`):
  since nothing here strips EXIF/metadata or re-encodes the image (Finding 5
  already covers the missing content validation), a polyglot PNG/JPEG that's
  simultaneously valid as some other executed format would pass through
  unmodified if such an execution path existed downstream. No such path was
  found in this codebase (no webserver executes files out of the storage
  bucket), so impact is currently theoretical — but the same fix
  (Finding 5: verify + re-encode on upload) closes it too.

### Web LLM attacks — MATCH (see `security-review.md` #2)

Direct hit. `writeup/Web LLM attacks/03-indirect-prompt-injection.md`'s core
pattern — an attacker plants an instruction inside content a privileged
process (the LLM) will read, causing it to act on injected instructions
instead of the intended data — is exactly what `app/gemini_client.py` is
exposed to via both the uploaded document image and the free-text
`example_expected_output` field. The category's general prevention checklist
item 2 ("treat all externally-sourced content ingested into an LLM's context
as untrusted data, not instructions — clearly delimit it") is precisely the
fix proposed in `security-review.md` Finding 2.

The category's lab 4, "exploiting insecure output handling in LLMs," is also
a partial match: `security-review.md` Finding 2 already notes that a
successful injection produces schema-valid-but-untrustworthy output that
flows unreviewed into the CSV. This app doesn't render LLM output as HTML/JS
(so it isn't exploitable as XSS the way lab 4 is), but the general pattern —
"content that's safe in one context can still cause harm if laundered
through an LLM response trusted downstream" — applies to the CSV/financial-
data-integrity angle instead. See `security-review.md` Finding 2 and the
existing CSV-injection note in Finding 7.

Labs 1-2 (excessive agency: an LLM API doing SQL/OS execution because the
underlying tool was never scoped down) are **not applicable** — Gemini here
has no tool-calling/function-calling capability wired up; `extract()`
(`gemini_client.py:89`) only does structured-output extraction, no agentic
actions. Labs 5-8 (AI *agent* destructive actions/exfiltration) are also
**not applicable** — there is no autonomous agent loop here, just a single
extract-and-return call per job.

---

## Checked, not found (categories with genuine but absent risk)

### Business logic vulnerabilities — checked, no new instance

The category's core pattern (trusting client-supplied values the server
should be authoritative over) is *related* to `security-review.md` Finding 3
(unvalidated `model_name` override) but that's already filed under a more
specific heading. Checked further for other instances:

- `MAX_BULK_FILES` / `MAX_UPLOAD_MB` are enforced server-side
  (`app/config.py`, checked in `api.py:46-47` and `:146-147`), not just
  client-side — no bypass found.
- No pricing/quantity/discount logic exists in this app (it's a document
  extraction tool, not e-commerce), so most of the category's specific
  patterns (infinite money, discount stacking) have no analog.
- `schema_name`/`custom_fields` selection (`api.py:74`) is user-controlled
  but only selects which Pydantic schema Gemini is asked to fill — it
  doesn't bypass any authorization or payment logic, so this isn't a
  business-logic flaw in the category's sense.

### Information disclosure — checked, no new instance beyond existing findings

- Flask's `debug=True` in `wsgi.py:12` is a real concern **but only if it
  ever ships to production** — the `render.yaml`/`Dockerfile` startCommand
  both use `gunicorn`, which doesn't go through `app.run(debug=True)` at
  all, so the debug flag only takes effect if someone runs `python wsgi.py`
  directly in production instead of through gunicorn. Worth a one-line
  hardening note even though current deployment config avoids it:
  **recommend removing `debug=True` from `wsgi.py:12` entirely**, or gating
  it behind an explicit `FLASK_DEBUG` env var, so a misconfigured or
  future deployment path can't accidentally expose Werkzeug's interactive
  debugger (which allows arbitrary code execution once triggered by an
  unhandled exception).
- No `.env` committed to the repo (confirmed via `.gitignore` presence and
  `.env.example` being the only tracked env file) — no version-control
  secret leakage found.
- Error messages returned to clients (`api.py` JSON error bodies) are
  short, generic strings (`"missing file"`, `"unsupported file type"`,
  etc.) — no stack traces or internal paths leak through the API layer.
  One partial exception: `job.error` on a failed job
  (`GET /api/v1/extract/<job_id>`, `api.py:180-181`) stores
  `str(exc)` from *any* unhandled exception in `tasks.py:111`, which could
  in principle include a raw exception message from boto3/psycopg2/genai
  containing internal detail (bucket names, connection info fragments) —
  worth reviewing what exception types can actually reach that path and
  whether any need to be caught and replaced with a generic message before
  being persisted to `Job.error` and returned to any caller (this compounds
  with Finding 1's missing access control — right now *anyone* can read
  `job.error` for *any* job_id).

### Race conditions — checked, no clear instance, one theoretical note

The app's job state machine (`app/tasks.py`, `app/reconcile.py`,
`app/background.py`) is explicitly designed around concurrent consumers (the
in-request fast-path thread, the cron worker, and local workers can all try
to claim the same job). The code comments in `background.py:1-23` show the
team already reasoned carefully about this — RQ's own dequeue/locking is
used as the single source of truth for "who owns this job," which is the
right pattern (per the category's own prevention checklist item 1: atomic
check-then-act at the data layer, not the app layer).

One theoretical gap, not confirmed exploitable: `reconcile.py:36-61` reads
all stale jobs in one query, then loops and commits mutations one row at a
time within a single session/transaction — if `requeue_stale_jobs()` runs
concurrently from two different processes (the in-request inline call in
`api.py:98-106` and a simultaneous cron tick), both could read the same
stale job before either commits, and both could enqueue a duplicate
`process_job` task for it. RQ's own job-claiming would likely prevent the
*processing* from double-running, but it's still two enqueue calls for one
logical job, which the current code doesn't guard against with a
row-level lock (`SELECT ... FOR UPDATE`) or a status transition guard
(e.g. re-checking status hasn't changed between the query and the
`UPDATE`/`enqueue` pair). Given the low practical odds of this exact overlap
and RQ's own idempotency at dequeue time, this is a low-severity,
defense-in-depth item rather than a confirmed bug — flagging per the
category's methodology (check-then-act atomicity) rather than as a proven
exploit.

### SSRF — checked, not applicable

No user-controlled URL is ever fetched server-side. `download_image`
(`storage.py:26-28`) and `upload_image` only take an internal storage key
(a UUID the app itself generated) or raw bytes — never a client-supplied
URL. There is no webhook/callback/"fetch from URL" feature anywhere in the
app. Not vulnerable to this category.

### XXE injection — checked, not applicable

No XML parsing anywhere in the app (`grep` for `lxml`, `xml.etree`,
`defusedxml`, or any XML-format file handling in `requirements.txt` and
`app/` returned nothing). All I/O is JSON (Gemini responses, API bodies)
or raw image bytes. Not applicable.

### Server-side template injection — checked, not applicable

The only template rendering is `render_template("index.html", ...)` in
`api.py:110-117`, using Flask's built-in Jinja2 with a fixed template file
and only server-controlled/config values passed as context (`max_bulk_files`,
`allowed_extensions`, `max_upload_mb`, `default_fields`) — no user input is
ever used to *construct* a template string. Standard Jinja2 auto-escaping
applies to all rendered values. Not applicable.

### Cross-site scripting / DOM-based vulnerabilities — checked, no instance found

`app/static/app.js` was reviewed in full. Every place that inserts
extraction-result data into the DOM uses `.textContent` (e.g.
`renderRowsTable` at `app.js:585-591`, `renderKeyValueTable` at
`app.js:606-611`), never `.innerHTML` with unsanitized data — confirmed by
grepping the file for `innerHTML` (only used with `""` to clear content,
never to insert data) and `insertAdjacentHTML` (not used at all). No
`postMessage`/`message` event listener exists (rules out the DOM-based
category's labs 1-3 entirely), no client-side redirect based on
URL/fragment data exists (rules out DOM-based open redirect), and no
`id`/`name`-attribute-driven global lookup pattern exists in the app's own
JS (rules out DOM clobbering). Reflected/stored XSS from the extracted
Gemini data is specifically **not exploitable** as XSS given the
`.textContent`-only rendering — this is a genuinely solid control worth
calling out positively.

### CSRF / CORS / Clickjacking — checked, not applicable (no session state)

All three categories fundamentally target apps with authenticated,
cookie-based session state — the entire attack model is "trick a victim's
already-authenticated browser into performing an action without consent."
This app has **no authentication or session concept at all** (which is
itself Finding 1 in `security-review.md`, from a different angle — an IDOR
rather than a CSRF risk, precisely *because* there's no session to protect).
No `Set-Cookie`, no CORS headers (`Access-Control-Allow-*`) set anywhere in
`api.py`, and no `X-Frame-Options`/CSP `frame-ancestors` header either —
but since there's no session to hijack via a framed click or a forged
cross-origin request, clickjacking/CSRF/CORS in the category's classic
sense don't apply *yet*. Flagging as a forward-looking note: **if
authentication is added later** (per Finding 1's fix), these three
categories become immediately relevant and should be re-reviewed at that
time — specifically: set `X-Frame-Options: DENY` and CSP `frame-ancestors`
preemptively regardless, since it costs nothing now and protects the day
session auth is added; don't wait for the auth work to also add the frame
header.

### Host header attacks / Web cache deception — checked, not applicable

Confirmed via grep: nothing in `app/` reads `request.headers['Host']`,
`X-Forwarded-Host`, or builds a URL from request host data — `url_for()` in
the templates only builds static-asset paths, not absolute URLs from Host.
No password-reset or email-link feature exists that could be poisoned. For
cache deception: Flask's `static_folder` serves genuinely static files only,
and no dynamic/per-job route shares a URL shape that a cache could confuse
with a static path (`/api/v1/extract/<job_id>` isn't a plausible target for
extension-based or prefix-based cache rules). No CDN/reverse-proxy caching
layer is configured in this repo (Render's free tier serves directly). Not
applicable at the current architecture.

### Request smuggling — checked, not applicable

Requires a front-end/back-end pair that disagree on request framing
(chunked vs. content-length). This app is a single Flask/gunicorn service
with no internal reverse-proxy chain visible in the repo (Render terminates
TLS and forwards directly to the gunicorn process per `render.yaml`). Not
applicable to the app layer reviewed here; would only become relevant if a
CDN/WAF is added in front of Render later, at which point re-review.

### Insecure deserialization / Prototype pollution — checked, not applicable

No native deserialization (`pickle`, `unserialize`) anywhere —
`requirements.txt` and all `app/*.py` files were checked; all
inter-process/API data is JSON via Pydantic models (`schemas.py`) or the
`google-genai` SDK's own response parsing. Prototype pollution is a
JavaScript-object-prototype-chain-specific bug class; `app/static/app.js`
never merges user-controllable input into an object via spread/`Object.assign`
in a way that could reach `__proto__` (the closest pattern, `_sanitize_row`
in `csv_export.py`, is server-side Python, which has no shared-prototype
concept). Not applicable.

### API testing category (mass assignment / SSPP) — checked, no new instance

- **Mass assignment**: `_create_job` (`api.py:66-87`) builds the `Job` row
  from an explicit, hand-picked set of fields read individually off
  `request.form`/`request.files` (`image_key`, `model_name`, `schema_name`,
  `custom_fields`, `example_image_key`, `example_expected_output`) — it does
  **not** do `Job(**request.form)` or any other blanket-bind pattern. No
  mass-assignment vector found; this is a positive control worth noting.
- **Server-side parameter pollution**: no internal HTTP requests are ever
  constructed from user input by concatenating strings into a URL/query
  string anywhere in this app (confirmed via review of `storage.py`,
  `gemini_client.py`, `model_resolver.py` — all use SDK client methods with
  structured parameters, e.g. `boto3`'s `put_object(Bucket=..., Key=...)`
  and the `google-genai` SDK's typed `generate_content(model=..., contents=...)`,
  never raw string-built URLs). Not applicable.
- **Hidden endpoint discovery via `OPTIONS`**: not specifically tested
  (would require live traffic against a running instance), but reviewing
  `app/api.py`'s blueprint registration shows only the 7 documented routes
  exist — no undocumented `PATCH`/`DELETE`/admin routes were found in the
  source.

### GraphQL / JWT / NoSQL injection / OAuth authentication / WebSockets / Authentication — not applicable

None of these apply to this codebase's architecture: no GraphQL endpoint
exists (Flask REST/JSON only), no JWT is issued or verified anywhere (no
auth token scheme at all — see Finding 1), the database is Postgres via
SQLAlchemy's ORM with no NoSQL store in use, no OAuth/SSO integration
exists, and no WebSocket endpoint is registered (the frontend uses plain
polling via `fetch()`, confirmed in `app.js:351-380`). The `Authentication`
category's writeup directory itself is empty in this collection (its
`README.md` doesn't exist), consistent with the app having no login/auth
system to test against — same underlying gap already covered as the root
cause of Finding 1.

### OS command injection — checked, not applicable

No `subprocess`, `os.system`, `os.popen`, or shell-invoking call exists
anywhere in `app/` (confirmed via search for `subprocess|os.system|os.popen|shell=True`
across the codebase — none found). All external interaction is via typed
SDK clients (boto3, google-genai, SQLAlchemy, redis-py, rq). Not applicable.

---

## Summary

| Category | Status |
|---|---|
| Access control vulnerabilities | **Match** — see `security-review.md` #1 |
| Web LLM attacks | **Match** — see `security-review.md` #2 |
| File upload vulnerabilities | **Partial match** — see `security-review.md` #5 |
| Business logic vulnerabilities | Checked, no new instance |
| Information disclosure | Checked — 2 minor hardening notes above (debug flag, error message leakage) |
| Race conditions | Checked — 1 theoretical low-severity note (stale-job double-enqueue) |
| SSRF | Not applicable |
| XXE injection | Not applicable |
| Server-side template injection | Not applicable |
| Cross-site scripting / DOM-based vulnerabilities | Checked, no instance — `.textContent`-only rendering is solid |
| CSRF / CORS / Clickjacking | Not applicable today (no session state) — recommend adding frame headers preemptively |
| Host header attacks / Web cache deception | Not applicable |
| Request smuggling | Not applicable (single-service architecture) |
| Insecure deserialization / Prototype pollution | Not applicable |
| API testing (mass assignment / SSPP) | Checked, no instance — explicit field-binding is a positive control |
| GraphQL / JWT / NoSQL injection / OAuth / WebSockets / Authentication | Not applicable (no matching architecture/feature) |
| OS command injection | Not applicable |

**New action items surfaced by this pass** (not already in `security-review.md`):
1. Remove or env-gate `debug=True` in `wsgi.py:12`.
2. Review what gets stored in `Job.error` via `str(exc)` in `tasks.py:111` — avoid persisting/returning raw internal exception text.
3. Add `X-Frame-Options: DENY` / CSP `frame-ancestors 'none'` now, preemptively, since it's free and matters the moment session auth is added.
4. Consider row-level locking (`SELECT ... FOR UPDATE`) in `reconcile.py:30-34` to close the theoretical concurrent-reconcile double-enqueue window.
