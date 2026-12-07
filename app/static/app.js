const form = document.getElementById("upload-form");
const statusEl = document.getElementById("status");
const statusIcon = document.getElementById("status-icon");
const statusText = document.getElementById("status-text");
const bulkSummaryEl = document.getElementById("bulk-summary");
const bulkStatusList = document.getElementById("bulk-status-list");
const resultToolbar = document.getElementById("result-toolbar");
const downloadCsvBtn = document.getElementById("download-csv-btn");
const resultContainer = document.getElementById("result-container");
const resultTable = document.getElementById("result-table");
const resultHead = resultTable.querySelector("thead");
const resultBody = resultTable.querySelector("tbody");

const bulkToggle = document.getElementById("bulk-toggle");
const fileInput = document.getElementById("file-input");
const fileInputLabel = document.getElementById("file-input-label");

const uploadProgressContainer = document.getElementById("upload-progress-container");
const uploadProgressFill = document.getElementById("upload-progress-fill");
const uploadProgressLabel = document.getElementById("upload-progress-label");

const submitBtn = document.getElementById("submit-btn");
const submitLabel = document.getElementById("submit-label");
const downloadCsvLabel = document.getElementById("download-csv-label");
const resultSkeleton = document.getElementById("result-skeleton");

// Locks the form while a submission is uploading or its job(s) are still
// running, so a second submit can't start a competing poll loop.
function setBusy(busy, label = "Extract data") {
  submitBtn.disabled = busy;
  submitBtn.classList.toggle("is-busy", busy);
  submitBtn.setAttribute("aria-busy", busy ? "true" : "false");
  submitLabel.textContent = label;
}

function showSkeleton(show) {
  resultSkeleton.hidden = !show;
}

const POLL_INTERVAL_MS = 3000;
// Plain numbers incl. thousands separators / decimals / sign, e.g. "-1,150.50".
const NUMERIC_RE = /^[-+]?\d[\d,]*(\.\d+)?$/;
const QUEUED_SLOW_MS = 45_000;
const PROCESSING_SLOW_MS = 90_000;

const ALLOWED_EXTENSIONS = (form.dataset.allowedExtensions || "")
  .split(",")
  .map((s) => s.trim().toLowerCase())
  .filter(Boolean);
const MAX_UPLOAD_MB = Number(form.dataset.maxUploadMb) || Infinity;

// Object URLs for bulk-mode result-row thumbnails, which outlive any single
// dropzone's clear cycle (they persist for as long as the results view is shown).
let bulkRowObjectUrls = [];
// Bumped on every new submission. Pollers capture it at start and stop as
// soon as it changes, so a job from an earlier submission that finishes late
// can't write its status or table into the current run's results.
let pollRun = 0;

// Owner token for the job(s) currently being tracked (single job, or a whole
// bulk batch — bulk uploads share one token per submission). Required on
// every status/CSV request for a job; see app/api.py's _load_owned_job.
let currentOwnerToken = null;

function authedFetch(url) {
  const headers = currentOwnerToken ? { "X-Owner-Token": currentOwnerToken } : {};
  return fetch(url, { headers });
}

function withOwnerToken(url) {
  if (!currentOwnerToken) return url;
  const separator = url.includes("?") ? "&" : "?";
  return `${url}${separator}owner_token=${encodeURIComponent(currentOwnerToken)}`;
}

const STATUS_META = {
  queued: { label: "Queued" },
  processing: { label: "Processing" },
  done: { label: "Done" },
  failed: { label: "Failed" },
};

function fileExtension(filename) {
  const parts = filename.split(".");
  return parts.length > 1 ? parts.pop().toLowerCase() : "";
}

function formatSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function validateFiles(files) {
  const errors = [];
  for (const file of files) {
    const ext = fileExtension(file.name);
    if (ALLOWED_EXTENSIONS.length > 0 && !ALLOWED_EXTENSIONS.includes(ext)) {
      errors.push(`"${file.name}" is not a supported type (${ALLOWED_EXTENSIONS.join(", ")}).`);
      continue;
    }
    if (file.size > MAX_UPLOAD_MB * 1024 * 1024) {
      errors.push(`"${file.name}" exceeds the ${MAX_UPLOAD_MB}MB limit.`);
    }
  }
  return errors;
}

// ── Image viewer ──
// Full-size preview of a chosen file. Native <dialog> gives focus trapping
// and Esc-to-close; clicking the backdrop or × also closes it. Clicking the
// image toggles between fit-to-screen and actual size for reading fine print.
const viewer = document.getElementById("image-viewer");
const viewerImg = document.getElementById("viewer-img");
const viewerBody = document.getElementById("viewer-body");

function openImageViewer(src, title) {
  viewerImg.src = src;
  viewerImg.alt = title;
  document.getElementById("viewer-title").textContent = title;
  viewer.classList.remove("is-zoomed");
  viewer.showModal();
}

viewerImg.addEventListener("click", (event) => {
  const zoomed = viewer.classList.toggle("is-zoomed");
  if (zoomed) {
    // Keep the clicked spot under the cursor after zooming in.
    const rect = viewerImg.getBoundingClientRect();
    const fx = (event.clientX - rect.left) / rect.width;
    const fy = (event.clientY - rect.top) / rect.height;
    requestAnimationFrame(() => {
      viewerBody.scrollLeft = fx * viewerImg.scrollWidth - viewerBody.clientWidth / 2;
      viewerBody.scrollTop = fy * viewerImg.scrollHeight - viewerBody.clientHeight / 2;
    });
  }
});

document.getElementById("viewer-close").addEventListener("click", () => viewer.close());

viewer.addEventListener("click", (event) => {
  // A click on the dialog element itself (not its contents) is the backdrop.
  if (event.target === viewer || event.target === viewerBody) viewer.close();
});

viewer.addEventListener("close", () => viewerImg.removeAttribute("src"));

function makePreviewable(el, src, title) {
  el.classList.add("is-previewable");
  el.title = `Preview ${title}`;
  el.setAttribute("aria-label", `Preview ${title}`);
  el.addEventListener("click", (event) => {
    event.preventDefault();
    event.stopPropagation();
    openImageViewer(src, title);
  });
}

// Wires drag-and-drop, click-to-browse validation, and thumbnail previews
// onto a dropzone + file input pair. Used for both the main document
// upload and the optional example-image upload, which need identical
// behavior. allowMultiple can be a function so the main dropzone can
// track the bulk-mode toggle dynamically; the example dropzone is
// always single-file, hence the `false` default.
function initDropzone({ dropzoneEl, inputEl, previewListEl, errorEl, allowMultiple = () => false }) {
  let objectUrls = [];

  function clearPreview() {
    for (const url of objectUrls) URL.revokeObjectURL(url);
    objectUrls = [];
    previewListEl.hidden = true;
    previewListEl.innerHTML = "";
    errorEl.hidden = true;
    errorEl.textContent = "";
    dropzoneEl.classList.remove("invalid");
  }

  function validateAndPreview(files) {
    clearPreview();
    if (files.length === 0) return;

    const errors = validateFiles(files);
    if (errors.length > 0) {
      dropzoneEl.classList.add("invalid");
      errorEl.hidden = false;
      errorEl.textContent = errors.join(" ");
    }

    previewListEl.hidden = false;
    for (const file of files) {
      const isImage = file.type.startsWith("image/");
      const item = document.createElement(isImage ? "button" : "div");
      item.className = "file-preview";

      if (isImage) {
        const url = URL.createObjectURL(file);
        objectUrls.push(url);
        item.type = "button";
        makePreviewable(item, url, file.name);
        const img = document.createElement("img");
        img.src = url;
        img.alt = "";
        item.appendChild(img);
      } else {
        const fallback = document.createElement("div");
        fallback.className = "file-preview-fallback";
        fallback.textContent = fileExtension(file.name) || "file";
        item.appendChild(fallback);
      }

      const name = document.createElement("span");
      name.className = "file-preview-name";
      name.textContent = file.name;
      name.title = file.name;

      const size = document.createElement("span");
      size.className = "file-preview-size";
      size.textContent = formatSize(file.size);

      item.append(name, size);
      previewListEl.appendChild(item);
    }
  }

  inputEl.addEventListener("change", () => {
    validateAndPreview(Array.from(inputEl.files));
  });

  ["dragenter", "dragover"].forEach((evt) => {
    dropzoneEl.addEventListener(evt, (event) => {
      event.preventDefault();
      dropzoneEl.classList.add("dragging");
    });
  });

  ["dragleave", "dragend"].forEach((evt) => {
    dropzoneEl.addEventListener(evt, () => {
      dropzoneEl.classList.remove("dragging");
    });
  });

  dropzoneEl.addEventListener("drop", (event) => {
    event.preventDefault();
    dropzoneEl.classList.remove("dragging");

    const dropped = Array.from(event.dataTransfer.files);
    if (dropped.length === 0) return;

    const dataTransfer = new DataTransfer();
    const filesToAssign = allowMultiple() ? dropped : [dropped[0]];
    for (const file of filesToAssign) {
      dataTransfer.items.add(file);
    }
    inputEl.files = dataTransfer.files;
    validateAndPreview(filesToAssign);
  });

  return { clearPreview };
}

const mainDropzone = initDropzone({
  dropzoneEl: document.getElementById("dropzone"),
  inputEl: fileInput,
  previewListEl: document.getElementById("file-preview-list"),
  errorEl: document.getElementById("file-validation-error"),
  allowMultiple: () => bulkToggle.checked,
});

const exampleDropzone = initDropzone({
  dropzoneEl: document.getElementById("example-dropzone"),
  inputEl: document.getElementById("example-file-input"),
  previewListEl: document.getElementById("example-file-preview-list"),
  errorEl: document.getElementById("example-file-validation-error"),
});

bulkToggle.addEventListener("change", () => {
  fileInput.multiple = bulkToggle.checked;
  fileInput.value = "";
  fileInputLabel.textContent = bulkToggle.checked ? "Documents" : "Document";
  mainDropzone.clearPreview();
});

// ── Fields to extract: tag input ──
// The chips are the source of truth; the hidden #fields-input textarea
// mirrors them as a comma list, so the submit handler reads it unchanged.
const FIELDS_STORAGE_KEY = "docxtract.fields";
const fieldsTagList = document.getElementById("fields-tags");
const fieldsEntry = document.getElementById("fields-entry");
const fieldsHidden = document.getElementById("fields-input");
const fieldsBox = document.getElementById("fields-box");
const fieldsCount = document.getElementById("fields-count");
const fieldsClear = document.getElementById("fields-clear");
const fieldsDefaultsText = document.getElementById("fields-defaults-text");
const fieldsDefaultButtons = Array.from(document.querySelectorAll("#fields-defaults .chip-add"));
const FIELDS_PLACEHOLDER = fieldsEntry.placeholder;
let fieldLabels = [];

// Mirrors _to_field_name in app/schemas.py, so "Vehicle No." and
// "vehicle_no" count as the same column before anything is submitted.
function fieldKey(label) {
  return label.trim().replace(/[^0-9a-zA-Z]+/g, "_").replace(/^_+|_+$/g, "").toLowerCase() || "field";
}

function renderFields() {
  const keys = fieldLabels.map(fieldKey);
  fieldsTagList.replaceChildren(...fieldLabels.map((label, i) => {
    const li = document.createElement("li");
    li.className = "field-tag";
    li.title = `CSV column: ${keys[i]}`;
    const text = document.createElement("span");
    text.className = "field-tag-text";
    text.textContent = label;
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "field-tag-remove";
    remove.setAttribute("aria-label", `Remove ${label}`);
    remove.textContent = "×";
    remove.addEventListener("click", (event) => {
      event.stopPropagation();
      fieldLabels.splice(i, 1);
      renderFields();
      fieldsEntry.focus();
    });
    li.append(text, remove);
    return li;
  }));

  const n = fieldLabels.length;
  fieldsHidden.value = fieldLabels.join(", ");
  fieldsCount.textContent = n ? `${n} column${n === 1 ? "" : "s"}` : "Optional";
  fieldsClear.hidden = n === 0;
  fieldsEntry.placeholder = n ? "Add another column…" : FIELDS_PLACEHOLDER;
  fieldsDefaultsText.textContent = n
    ? "Add standard invoice fields:"
    : "Leave empty to use the standard invoice fields:";
  for (const btn of fieldsDefaultButtons) {
    btn.disabled = keys.includes(fieldKey(btn.dataset.field));
  }
  try {
    localStorage.setItem(FIELDS_STORAGE_KEY, JSON.stringify(fieldLabels));
  } catch {
    // Storage can be unavailable (private mode); remembering is optional.
  }
}

function flashField(index) {
  const chip = fieldsTagList.children[index];
  if (!chip) return;
  chip.classList.remove("is-duplicate");
  void chip.offsetWidth; // restart the animation
  chip.classList.add("is-duplicate");
}

function addFields(text) {
  const labels = text.split(/[\t,\n]+/).map((p) => p.trim()).filter(Boolean);
  let duplicate = -1;
  for (const label of labels) {
    const existing = fieldLabels.findIndex((l) => fieldKey(l) === fieldKey(label));
    if (existing === -1) fieldLabels.push(label);
    else duplicate = existing;
  }
  renderFields();
  if (duplicate !== -1) flashField(duplicate);
}

function commitFieldsEntry() {
  if (fieldsEntry.value.trim()) addFields(fieldsEntry.value);
  fieldsEntry.value = "";
}

fieldsEntry.addEventListener("keydown", (event) => {
  if (event.key === "Enter" || event.key === "," || (event.key === "Tab" && fieldsEntry.value.trim())) {
    event.preventDefault();
    commitFieldsEntry();
  } else if (event.key === "Backspace" && !fieldsEntry.value && fieldLabels.length) {
    // Backspace on an empty entry pulls the last chip back for editing.
    fieldsEntry.value = fieldLabels.pop();
    renderFields();
    event.preventDefault();
  }
});

fieldsEntry.addEventListener("paste", (event) => {
  const text = event.clipboardData?.getData("text") ?? "";
  if (/[\t,\n]/.test(text)) {
    event.preventDefault();
    addFields(fieldsEntry.value + text);
    fieldsEntry.value = "";
  }
});

fieldsEntry.addEventListener("blur", commitFieldsEntry);

fieldsBox.addEventListener("click", (event) => {
  if (event.target === fieldsBox || event.target === fieldsTagList) fieldsEntry.focus();
});

fieldsClear.addEventListener("click", () => {
  fieldLabels = [];
  renderFields();
  fieldsEntry.focus();
});

for (const btn of fieldsDefaultButtons) {
  btn.addEventListener("click", () => addFields(btn.dataset.field));
}

try {
  const saved = JSON.parse(localStorage.getItem(FIELDS_STORAGE_KEY) || "[]");
  if (Array.isArray(saved)) fieldLabels = saved.filter((l) => typeof l === "string" && l.trim());
} catch {
  fieldLabels = [];
}
renderFields();

// ── Try a sample ──
// Loads a bundled sample bill into the main file input as if the user had
// picked it, so it goes through the same validation, preview and upload.
const sampleButtons = Array.from(document.querySelectorAll(".sample-btn"));
const fileValidationError = document.getElementById("file-validation-error");

// Any manual pick (or drop) clears the "sample selected" highlight.
fileInput.addEventListener("change", () => {
  for (const b of sampleButtons) b.classList.remove("is-selected");
});

for (const btn of sampleButtons) {
  btn.addEventListener("click", async () => {
    btn.disabled = true;
    try {
      const response = await fetch(btn.dataset.sample);
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const blob = await response.blob();
      const name = btn.dataset.sample.split("?")[0].split("/").pop();
      const transfer = new DataTransfer();
      transfer.items.add(new File([blob], name, { type: blob.type || "image/jpeg" }));
      fileInput.files = transfer.files;
      fileInput.dispatchEvent(new Event("change"));

      fieldLabels = [];
      if (btn.dataset.fields) addFields(btn.dataset.fields);
      else renderFields();

      btn.classList.add("is-selected");
      submitBtn.focus();
    } catch (err) {
      fileValidationError.hidden = false;
      fileValidationError.textContent = `Couldn't load the sample (${err.message}). Try again or upload your own file.`;
    } finally {
      btn.disabled = false;
    }
  });
}

// Registered before the main submit handler so typed-but-unadded text counts.
form.addEventListener("submit", commitFieldsEntry);

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  resetResults();

  const fieldsInput = document.getElementById("fields-input");
  const exampleFileInput = document.getElementById("example-file-input");
  const exampleOutputInput = document.getElementById("example-output-input");

  const files = Array.from(fileInput.files);

  if (bulkToggle.checked && files.length === 0) {
    setSimpleStatus("Choose at least one file.");
    return;
  }

  const validationErrors = [
    ...validateFiles(files),
    ...(exampleFileInput.files[0] ? validateFiles([exampleFileInput.files[0]]) : []),
  ];
  if (validationErrors.length > 0) {
    setSimpleStatus(validationErrors.join(" "));
    return;
  }

  const body = new FormData();
  if (bulkToggle.checked) {
    for (const file of files) {
      body.append("files", file);
    }
  } else {
    body.append("file", files[0]);
  }

  if (fieldsInput.value.trim()) {
    body.append("fields", fieldsInput.value.trim());
  }
  if (exampleFileInput.files[0]) {
    body.append("example_file", exampleFileInput.files[0]);
  }
  if (exampleOutputInput.value.trim()) {
    body.append("example_expected_output", exampleOutputInput.value.trim());
  }

  const endpoint = bulkToggle.checked ? "/api/v1/extract/bulk" : "/api/v1/extract";

  setBusy(true, "Uploading…");

  let data;
  try {
    data = await uploadWithProgress(endpoint, body);
  } catch (err) {
    hideUploadProgress();
    setBusy(false);
    setJobStatus("failed", `Upload failed: ${err.message}`);
    return;
  }
  hideUploadProgress();
  currentOwnerToken = data.owner_token || null;
  setBusy(true, "Extracting…");
  showSkeleton(true);

  if (bulkToggle.checked) {
    startBulkPoll(data.job_ids, files);
  } else {
    setJobStatus("queued", "Queued, waiting for extraction...");
    startPoll(data.job_id);
  }
});

function uploadWithProgress(url, formData) {
  showUploadProgress();
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", url);

    xhr.upload.addEventListener("progress", (event) => {
      if (event.lengthComputable) {
        const pct = Math.round((event.loaded / event.total) * 100);
        uploadProgressFill.style.width = `${pct}%`;
        uploadProgressLabel.textContent = `Uploading... ${pct}%`;
      }
    });

    xhr.addEventListener("load", () => {
      let parsed = {};
      try {
        parsed = JSON.parse(xhr.responseText);
      } catch {
        // ignore parse failure, handled by status check below
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(parsed);
      } else {
        reject(new Error(parsed.error || xhr.statusText || "upload failed"));
      }
    });

    xhr.addEventListener("error", () => reject(new Error("network error during upload")));
    xhr.addEventListener("abort", () => reject(new Error("upload aborted")));

    xhr.send(formData);
  });
}

function showUploadProgress() {
  uploadProgressContainer.hidden = false;
  uploadProgressFill.style.width = "0%";
  uploadProgressLabel.textContent = "Uploading... 0%";
}

function hideUploadProgress() {
  uploadProgressContainer.hidden = true;
}

function resetResults() {
  pollRun += 1;
  // On desktop the results sit beside the form; stacked layouts scroll
  // down so the user sees progress.
  if (!window.matchMedia("(min-width: 1024px)").matches) {
    document.getElementById("results-card").scrollIntoView({ behavior: "smooth", block: "start" });
  }
  document.getElementById("results-empty").hidden = true;
  showSkeleton(false);
  resultContainer.hidden = true;
  resultToolbar.hidden = true;
  bulkSummaryEl.hidden = true;
  bulkSummaryEl.textContent = "";
  bulkStatusList.hidden = true;
  bulkStatusList.innerHTML = "";
  resultHead.innerHTML = "";
  resultBody.innerHTML = "";

  for (const url of bulkRowObjectUrls) URL.revokeObjectURL(url);
  bulkRowObjectUrls = [];
}

function setSimpleStatus(text) {
  statusEl.hidden = false;
  statusIcon.className = "status-icon";
  statusText.className = "";
  statusText.textContent = text;
}

function setJobStatus(state, label, note) {
  statusEl.hidden = false;
  statusIcon.className = `status-icon is-${state}`;
  statusText.className = `status-text is-${state}`;
  statusText.textContent = label;

  let noteEl = statusEl.querySelector(".status-note");
  if (note) {
    if (!noteEl) {
      noteEl = document.createElement("span");
      noteEl.className = "status-note";
      statusEl.appendChild(noteEl);
    }
    noteEl.textContent = note;
  } else if (noteEl) {
    noteEl.remove();
  }
}

function slowWaitNote(status, elapsedMs, error) {
  if (error && error.startsWith("quota_exhausted:")) {
    return "Extraction is temporarily unavailable (API quota reached) — this job will retry automatically, which may take longer than usual.";
  }
  if (status === "queued" && elapsedMs > QUEUED_SLOW_MS) {
    return "This can take a few minutes — jobs are processed in batches, not instantly.";
  }
  if (status === "processing" && elapsedMs > PROCESSING_SLOW_MS) {
    return "Still working — this can include automatic retries on transient errors.";
  }
  return null;
}

async function startPoll(jobId) {
  const startedAt = Date.now();
  const run = pollRun;

  async function tick() {
    if (run !== pollRun) return;
    let data;
    try {
      const response = await authedFetch(`/api/v1/extract/${jobId}`);
      data = await response.json();
    } catch {
      // Transient network blip: keep polling rather than stalling silently.
      setTimeout(tick, POLL_INTERVAL_MS);
      return;
    }
    if (run !== pollRun) return; // superseded while the request was in flight
    const elapsed = Date.now() - startedAt;

    if (data.status === "done") {
      showSkeleton(false);
      setBusy(false);
      setJobStatus("done", `Extraction complete (model: ${data.model_used})`);
      renderResult(data.rows ? { rows: data.rows } : data.result, data.field_order);
      showDownloadButton(withOwnerToken(`/api/v1/extract/${jobId}/csv`));
      return;
    }

    if (data.status === "failed") {
      showSkeleton(false);
      setBusy(false);
      setJobStatus("failed", `Extraction failed: ${data.error || "unknown error"}`);
      return;
    }

    setJobStatus(
      data.status,
      STATUS_META[data.status]?.label || data.status,
      slowWaitNote(data.status, elapsed, data.error)
    );
    setTimeout(tick, POLL_INTERVAL_MS);
  }

  tick();
}

function startBulkPoll(jobIds, files) {
  bulkStatusList.hidden = false;
  bulkSummaryEl.hidden = false;

  const rowsByJobId = new Map();
  const rowElements = new Map();
  const startedAt = new Map(jobIds.map((id) => [id, Date.now()]));
  let bulkFieldOrder = null;

  jobIds.forEach((jobId, i) => {
    const file = files[i];
    const row = document.createElement("li");
    row.className = "bulk-file-row";

    if (file && file.type.startsWith("image/")) {
      const url = URL.createObjectURL(file);
      bulkRowObjectUrls.push(url);
      const thumb = document.createElement("button");
      thumb.type = "button";
      thumb.className = "thumb-btn";
      makePreviewable(thumb, url, file.name);
      const img = document.createElement("img");
      img.src = url;
      img.alt = "";
      thumb.appendChild(img);
      row.appendChild(thumb);
    } else {
      const fallback = document.createElement("div");
      fallback.className = "file-preview-fallback";
      fallback.textContent = file ? fileExtension(file.name) || "file" : "file";
      row.appendChild(fallback);
    }

    const name = document.createElement("span");
    name.className = "bulk-file-name";
    name.textContent = file ? file.name : jobId;
    name.title = name.textContent;

    const badge = document.createElement("span");
    badge.className = "status-badge";
    const icon = document.createElement("span");
    icon.className = "status-icon is-queued";
    const text = document.createElement("span");
    text.className = "status-text is-queued";
    text.textContent = "Queued";
    badge.append(icon, text);

    row.append(name, badge);
    bulkStatusList.appendChild(row);
    rowElements.set(jobId, { icon, text });
  });

  const pending = new Set(jobIds);
  const run = pollRun;
  updateBulkSummary(jobIds.length, rowsByJobId.size, 0, pending.size);

  async function tick() {
    if (run !== pollRun) return;
    let failedCount = 0;

    for (const jobId of Array.from(pending)) {
      let data;
      try {
        const response = await authedFetch(`/api/v1/extract/${jobId}`);
        data = await response.json();
      } catch {
        continue; // transient network error; retried on the next tick
      }
      if (run !== pollRun) return; // superseded while the request was in flight
      const { icon, text } = rowElements.get(jobId);
      const elapsed = Date.now() - startedAt.get(jobId);

      if (data.status === "done") {
        icon.className = "status-icon is-done";
        text.className = "status-text is-done";
        text.textContent = "Done";
        // data.rows are the CSV's own rows; data.result is the fallback for
        // a server that predates them.
        rowsByJobId.set(jobId, data.rows ? { rows: data.rows } : data.result);
        if (!bulkFieldOrder && data.field_order) {
          // Bulk uploads share one fields/example submission across the
          // whole batch (see app/api.py's _upload_shared_example), so every
          // job in this batch has the same field_order — the first
          // completed job's order applies to all of them.
          bulkFieldOrder = data.field_order;
        }
        pending.delete(jobId);
      } else if (data.status === "failed") {
        icon.className = "status-icon is-failed";
        text.className = "status-text is-failed";
        // Show the reason inline (truncated by CSS), full text on hover.
        text.textContent = `Failed: ${data.error || "unknown error"}`;
        text.title = data.error || "unknown error";
        pending.delete(jobId);
      } else {
        icon.className = `status-icon is-${data.status}`;
        text.className = `status-text is-${data.status}`;
        const note = slowWaitNote(data.status, elapsed, data.error);
        text.textContent = (STATUS_META[data.status]?.label || data.status) + (note ? " (slow)" : "");
        text.title = note || "";
      }
    }

    for (const [, { text }] of rowElements) {
      if (text.className.includes("is-failed")) failedCount += 1;
    }

    updateBulkSummary(jobIds.length, rowsByJobId.size, failedCount, pending.size);

    if (pending.size > 0) {
      setTimeout(tick, POLL_INTERVAL_MS);
    } else {
      const doneCount = rowsByJobId.size;
      const total = jobIds.length;
      showSkeleton(false);
      setBusy(false);
      if (doneCount === total) {
        setJobStatus("done", `All ${total} files extracted`);
      } else if (doneCount === 0) {
        setJobStatus("failed", `All ${total} files failed — see the reasons above`);
      } else {
        setJobStatus(
          "partial",
          `${doneCount} of ${total} files extracted, ${total - doneCount} failed`,
          "The table and CSV include only the files that succeeded. Re-upload the failed ones to retry."
        );
      }
      if (doneCount > 0) {
        renderBulkResults(rowsByJobId, bulkFieldOrder);
        showDownloadButton(
          withOwnerToken(`/api/v1/extract/csv?job_ids=${jobIds.join(",")}`),
          `Download CSV (${doneCount} ${doneCount === 1 ? "file" : "files"})`
        );
      }
    }
  }

  tick();
}

function updateBulkSummary(total, done, failed, pending) {
  const parts = [`${done} of ${total} done`];
  if (failed) parts.push(`${failed} failed`);
  if (pending) parts.push(`${pending} in progress`);
  bulkSummaryEl.textContent = parts.join(" · ");
}

function showDownloadButton(url, label = "Download CSV") {
  resultToolbar.hidden = false;
  // Set the label span only, so the button's icon survives.
  downloadCsvLabel.textContent = label;
  downloadCsvBtn.onclick = () => {
    window.location.href = url;
  };
}

function renderResult(result, fieldOrder) {
  resultContainer.hidden = false;

  if (Array.isArray(result.rows)) {
    renderRowsTable(result.rows, fieldOrder);
  } else {
    renderKeyValueTable(result, fieldOrder);
  }
}

function renderBulkResults(rowsByJobId, fieldOrder) {
  resultContainer.hidden = false;

  const allRows = [];
  for (const [jobId, result] of rowsByJobId) {
    const rows = Array.isArray(result.rows) ? result.rows : flattenKeyValueResult(result);
    for (const row of rows) {
      allRows.push({ job_id: jobId, ...row });
    }
  }
  // job_id is prepended per-row above and isn't part of any schema's
  // field_order, so it needs to lead the column list explicitly.
  renderRowsTable(allRows, fieldOrder ? ["job_id", ...fieldOrder] : null);
}

function flattenKeyValueResult(result) {
  const { line_items, ...header } = result;
  if (Array.isArray(line_items) && line_items.length > 0) {
    return line_items.map((item) => ({ ...header, ...item }));
  }
  return [header];
}

function renderRowsTable(rows, fieldOrder) {
  if (rows.length === 0) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.textContent = "No rows extracted.";
    row.appendChild(cell);
    resultBody.appendChild(row);
    return;
  }

  // Column order follows the backend's field_order (the user's requested
  // order, or the fixed schema's declared order) when available — the raw
  // result's own key order isn't reliable, since Gemini's response_schema
  // constrains field names, not JSON emission order. Falls back to
  // discovery order (first-seen key across rows) only if field_order is
  // missing, e.g. a stale cached response from before this was added.
  const seen = new Set();
  const columns = [];
  for (const col of fieldOrder || []) {
    if (!seen.has(col)) {
      seen.add(col);
      columns.push(col);
    }
  }
  for (const row of rows) {
    for (const key of Object.keys(row)) {
      if (!seen.has(key)) {
        seen.add(key);
        columns.push(key);
      }
    }
  }

  // Right-align columns whose every non-empty value is a plain number
  // (amounts, weights), so figures line up by place value.
  const numericCols = new Set(
    columns.filter((col) => {
      const values = rows.map((r) => r[col]).filter((v) => v !== undefined && v !== null && v !== "");
      return values.length > 0 && values.every((v) => NUMERIC_RE.test(String(v).trim()));
    })
  );

  const headRow = document.createElement("tr");
  for (const col of columns) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = col;
    if (numericCols.has(col)) th.className = "num";
    headRow.appendChild(th);
  }
  resultHead.appendChild(headRow);

  for (const rowData of rows) {
    const row = document.createElement("tr");
    for (const col of columns) {
      const cell = document.createElement("td");
      const value = rowData[col];
      cell.textContent = value === undefined || value === null ? "" : value;
      if (numericCols.has(col)) cell.className = "num";
      row.appendChild(cell);
    }
    resultBody.appendChild(row);
  }
}

function renderKeyValueTable(result, fieldOrder) {
  // field_order excludes line_items deliberately (it's nested/tabular, not
  // a flat field) — append it at the end if the result has it, so it's
  // still shown, just last rather than wherever Object.keys() happened to
  // put it.
  const keys = fieldOrder && fieldOrder.length ? fieldOrder.filter((k) => k in result) : Object.keys(result);
  const ordered = "line_items" in result && !keys.includes("line_items") ? [...keys, "line_items"] : keys;

  for (const key of ordered) {
    const value = result[key];
    const row = document.createElement("tr");
    const keyCell = document.createElement("td");
    const valueCell = document.createElement("td");
    keyCell.textContent = key;
    valueCell.textContent =
      value === null || value === undefined ? "" : typeof value === "object" ? JSON.stringify(value, null, 2) : value;
    row.append(keyCell, valueCell);
    resultBody.appendChild(row);
  }
}
