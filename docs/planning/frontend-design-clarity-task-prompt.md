## Task: Reduce ambiguous/unclear design on the DocXtract frontend

DocXtract is a document-extraction pipeline (image → Gemini → structured
JSON/CSV) with a Flask backend and a plain HTML/CSS/JS frontend (no build
step, no framework — Apple HIG-style design system using CSS custom
properties, dark mode via `prefers-color-scheme`) at
`app/templates/index.html`, `app/static/app.js`, `app/static/style.css`.

**Important, verify-before-assuming**: `app/static/style.css` already
contains a substantial set of classes that are NOT currently used by
`index.html`/`app.js` — `.dropzone`, `.dropzone.dragging`,
`.dropzone.invalid`, `.file-preview-list`, `.file-preview`,
`#upload-progress-container`/`#upload-progress-bar`/`#upload-progress-fill`,
`.status-badge`/`.status-icon.is-queued/is-processing/is-done/is-failed`,
`.bulk-file-row`. This strongly suggests a prior pass (possibly a linter or
a previous session) built out styling for drag-and-drop, file previews,
upload progress, and richer status badges, but the markup/JS to actually use
them was never finished or was reverted. Read all three files fully and
diff what CSS classes exist against what's actually referenced in
`index.html`/`app.js` before proposing anything — some of "the design
problem" may already be half-solved in CSS and just needs wiring up, which
changes the plan significantly (wire up existing styles vs. design new
ones from scratch).

## What "ambiguous/unclear design" means here — starting observations

These are the concrete instances of unclear/ambiguous design already
visible in the current markup and copy (verify each against the live code,
don't take this list as complete or unquestionable):

- **The "Fields to extract" textarea's relationship to the default schema
  is unclear.** The label says "Leave blank to use the default invoice
  fields" but nothing in the UI shows what those default fields actually
  are (`vendor_name`, `invoice_number`, `invoice_date`, `due_date`,
  `currency`, `subtotal`, `tax`, `total_amount`, `line_items` — see
  `app/schemas.py:InvoiceExtraction`). A user has to guess or trial-and-error
  to find out what they get by default.
- **The example-image "expected output" field has an ambiguous format
  contract.** The placeholder shows a comma-separated `key: value` style,
  but the backend (`app/gemini_client.py`) just passes this as free text to
  Gemini with no parsing/validation — it's not clear to the user whether
  this needs to follow any particular structure, be exhaustive, or if
  partial/loose descriptions work equally well.
  Vague copy ("An explanation ... is welcome, not just the value.")
  encourages an unstructured input but the interaction model isn't spelled
  out (does more detail always help? is there a length limit?).
- **Bulk mode's interaction with custom fields and the example image is
  unstated.** When bulk mode is on, does the same custom-fields list and
  example image apply to every file in the batch, or per-file? (Check
  `app/api.py:_create_job`/`_upload_shared_example` — the actual backend
  behavior is "one shared example + fields applied identically to every
  file in the batch." Nothing in the UI says this; a user could reasonably
  assume each file gets independent handling.)
  Now that `app.js`'s bulk toggle just flips `fileInput.multiple`, this
  assumption is easy for a user to get wrong.
- **No visible indication of what happens on partial bulk failure.** If 3
  of 10 bulk files succeed and 7 fail, is that communicated as a whole, or
  does the user have to read each row? (Check current `pollBulk` in
  `app.js` — verify what it actually surfaces today.)
- **The "Download CSV" button's scope is ambiguous in bulk mode** — is it
  one CSV per file, or one combined CSV for the whole batch? (Backend has
  both `GET /api/v1/extract/<job_id>/csv` and
  `GET /api/v1/extract/csv?job_ids=...` — check which one the bulk UI path
  actually wires up and whether that's communicated to the user before
  they click.)
- **No affordance distinguishing the two example-image usages**: is the
  example used to teach Gemini the mapping for this one upload only, or
  does it get remembered for future uploads in the same session? (Check
  backend: `example_image_key`/`example_expected_output` are stored per
  `Job` row — confirm there's no session/persistence beyond a single
  submission, and make sure the UI doesn't imply otherwise.)
- **Result table column meaning isn't always self-evident** for the
  dynamic custom-fields case — column headers come directly from
  whatever the user typed into "Fields to extract" (sanitized via
  `app/schemas.py:_to_field_name`), so if the user typed ambiguous labels,
  the resulting table columns inherit that ambiguity with no way to see
  which original label produced which column.

## What to do

1. **Research first.** Use the browser to look at how well-regarded
   form-heavy tools handle disclosure of "what will happen" before a
   user commits to an action with unclear/non-obvious behavior (progressive
   disclosure patterns, inline hints vs. tooltips vs. example previews,
   empty-state communication). Keep findings relevant to a plain HTML/CSS/JS
   context with no framework — don't recommend a framework/build-step
   change unless there's a strong reason, and flag that tradeoff explicitly
   if you do.
2. **Read the actual current files in full** — `app/templates/index.html`,
   `app/static/app.js`, `app/static/style.css`, `app/schemas.py`,
   `app/api.py` — before proposing anything. Confirm or correct each
   observation above against the real code; don't assume the list above is
   accurate or exhaustive. In particular, resolve the unused-CSS-classes
   question first, since it changes the scope of the work.
3. **Produce a plan** (do not implement yet) that addresses genuine
   ambiguity — i.e., places where a user cannot predict what will happen
   before they act, or cannot interpret what happened after they did.
   Explicitly separate this from raw "lack of feedback" (progress
   spinners, polling status) — that's a different, already-scoped task
   (see `frontend-feedback-task-prompt.md` in the repo root, for context
   only, not to redo). For each ambiguity fixed, state:
   - What's unclear today (cite the file/line).
   - The minimal UI/copy change that resolves it.
   - Whether it needs any backend change (e.g., exposing schema field
     names via an API/template context so the frontend doesn't have to
     hardcode them) — flag any such change explicitly with justification.
4. Stop after the plan — do not start implementing. Present the plan and
   wait for confirmation before writing code.

## Constraints
- No new frontend framework/build step unless justified and flagged.
- Preserve and prefer completing the existing Apple HIG-style visual
  language and the already-written-but-unused CSS (dropzone, file preview,
  upload progress, status badge classes) over inventing new patterns from
  scratch, unless you find a concrete reason those don't fit.
- Don't touch backend files unless the plan genuinely requires it — flag
  explicitly and justify why client-side-only copy/markup changes aren't
  sufficient.
