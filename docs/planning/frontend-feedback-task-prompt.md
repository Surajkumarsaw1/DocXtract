## Task: Improve frontend user feedback for DocXtract

DocXtract is a document-extraction pipeline (image → Gemini → structured JSON/CSV)
with a Flask backend and a plain HTML/CSS/JS frontend (Apple HIG-style design
system, dark mode support) at `app/templates/index.html`, `app/static/app.js`,
`app/static/style.css`. Backend: `POST /api/v1/extract` (single) and
`POST /api/v1/extract/bulk` (bulk, capped by `MAX_BULK_FILES`) enqueue async
jobs; the client polls `GET /api/v1/extract/<job_id>` every 3s
(`POLL_INTERVAL_MS` in `app.js`) until `status` is `done` or `failed`.

**The problem, observed directly in current code**: user feedback during the
upload → queued → processing → done/failed lifecycle is minimal. Concretely,
in `app/static/app.js`:
- No upload progress indicator — `fetch()` gives no progress events, so a
  large bulk upload just shows "Uploading..." with no percentage/spinner
  until the request completes.
- No visual distinction between job states beyond swapping text
  (`setStatus` just sets `textContent` — no spinner, color, or icon for
  queued/processing/done/failed).
- No estimated wait time shown, even though the backend's own README notes
  jobs can sit "queued" for up to ~5 minutes in the worst case (GitHub
  Actions cron worker, burst mode) — the user has no idea if 3 seconds or
  3 minutes is normal.
- No client-side file validation feedback before submit (extension/size
  checks exist server-side in `app/api.py:_allowed_file`,
  `Config.MAX_UPLOAD_MB`, but the user only finds out after a full
  upload+response round trip).
- No drag-and-drop for file inputs — plain `<input type="file">`.
- No file preview/thumbnail after selecting an image.
- Bulk mode status list (`pollBulk` in `app.js`) is a flat `<li>` text list,
  no per-file thumbnails, no progress bar, no summary counts until fully
  done.
- No retry-attempt visibility — the backend retries failed Gemini calls
  (`Retry(max=3, interval=[10,30,60])` in `app/api.py`) but the frontend
  only ever shows `job.status`, which stays "queued"/"processing"
  throughout a retry cycle — the user can't tell a retry is happening vs.
  the job being stuck.
- No toast/inline error styling — errors just replace the status text with
  `Error: ...` in the same plain `<p id="status">`.

## What to do

1. **Research first.** Use the browser to look at how comparable
   upload-and-poll tools handle this well (e.g. what does a well-regarded
   file-upload UX pattern look like for async processing with unknown
   wait times — progress states, skeleton loaders, optimistic UI,
   estimated-time messaging). Keep it lightweight — this is a plain
   HTML/CSS/JS frontend with no build step and no framework; don't
   recommend introducing React/Vue/a bundler unless there's a strong
   reason and you flag the tradeoff explicitly.
2. **Read the actual current files** before proposing anything:
   `app/templates/index.html`, `app/static/app.js`, `app/static/style.css`,
   and `app/api.py` (for exact response shapes/status codes/error format
   the frontend needs to react to). Don't assume — verify field names and
   states against the real code.
3. **Produce a plan** (do not implement yet) covering, at minimum:
   - Visual state design for queued/processing/done/failed (spinner,
     color, icon — consistent with the existing Apple HIG-style CSS
     custom properties already in `style.css`, including dark mode).
   - Upload progress (note: `fetch()` doesn't expose upload progress
     natively — decide whether `XMLHttpRequest` or another approach is
     warranted, and say why).
   - Client-side pre-validation (extension, size) mirroring
     `Config.ALLOWED_EXTENSIONS`/`Config.MAX_UPLOAD_MB` before the
     network request fires.
   - Bulk-mode per-file visual feedback (not just a text list).
   - How to communicate "this can take a few minutes" honestly given the
     real burst-mode worker latency, without either over-promising
     speed or making the tool feel broken.
   - Explicit non-goals — call out anything you're deliberately not
     fixing and why, to keep scope tight.
4. Stop after the plan — do not start implementing. Present the plan and
   wait for confirmation before writing code.

## Constraints
- No new frontend framework/build step unless justified and flagged.
- Preserve the existing Apple HIG-style visual language already in
  `style.css` — extend it, don't replace it.
- Don't touch backend files unless the plan genuinely requires a new
  endpoint/field (e.g. if you decide progress needs a new signal from the
  server) — flag any such backend change explicitly and explain why
  client-side polling of the existing `/api/v1/extract/<job_id>` endpoint
  isn't sufficient first.
