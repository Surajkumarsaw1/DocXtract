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

const POLL_INTERVAL_MS = 3000;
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
      const item = document.createElement("div");
      item.className = "file-preview";

      if (file.type.startsWith("image/")) {
        const url = URL.createObjectURL(file);
        objectUrls.push(url);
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

  let data;
  try {
    data = await uploadWithProgress(endpoint, body);
  } catch (err) {
    hideUploadProgress();
    setSimpleStatus(`Error: ${err.message}`);
    return;
  }
  hideUploadProgress();
  currentOwnerToken = data.owner_token || null;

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

  async function tick() {
    const response = await authedFetch(`/api/v1/extract/${jobId}`);
    const data = await response.json();
    const elapsed = Date.now() - startedAt;

    if (data.status === "done") {
      setJobStatus("done", `Done (model: ${data.model_used})`);
      renderResult(data.result, data.field_order);
      showDownloadButton(withOwnerToken(`/api/v1/extract/${jobId}/csv`));
      return;
    }

    if (data.status === "failed") {
      setJobStatus("failed", `Failed: ${data.error || "unknown error"}`);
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
      const img = document.createElement("img");
      img.src = url;
      img.alt = "";
      row.appendChild(img);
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
  updateBulkSummary(jobIds.length, rowsByJobId.size, 0, pending.size);

  async function tick() {
    let failedCount = 0;

    for (const jobId of Array.from(pending)) {
      const response = await authedFetch(`/api/v1/extract/${jobId}`);
      const data = await response.json();
      const { icon, text } = rowElements.get(jobId);
      const elapsed = Date.now() - startedAt.get(jobId);

      if (data.status === "done") {
        icon.className = "status-icon is-done";
        text.className = "status-text is-done";
        text.textContent = "Done";
        rowsByJobId.set(jobId, data.result);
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
        text.textContent = "Failed";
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
      setJobStatus(
        doneCount === jobIds.length ? "done" : "failed",
        `Done: ${doneCount}/${jobIds.length} succeeded`
      );
      if (doneCount > 0) {
        renderBulkResults(rowsByJobId, bulkFieldOrder);
        showDownloadButton(
          withOwnerToken(`/api/v1/extract/csv?job_ids=${jobIds.join(",")}`),
          `Download CSV (all ${doneCount} files)`
        );
      }
    }
  }

  tick();
}

function updateBulkSummary(total, done, failed, pending) {
  bulkSummaryEl.textContent = `${done} of ${total} done, ${failed} failed, ${pending} in progress`;
}

function showDownloadButton(url, label = "Download CSV") {
  resultToolbar.hidden = false;
  downloadCsvBtn.textContent = label;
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

  const headRow = document.createElement("tr");
  for (const col of columns) {
    const th = document.createElement("th");
    th.textContent = col;
    headRow.appendChild(th);
  }
  resultHead.appendChild(headRow);

  for (const rowData of rows) {
    const row = document.createElement("tr");
    for (const col of columns) {
      const cell = document.createElement("td");
      const value = rowData[col];
      cell.textContent = value === undefined || value === null ? "" : value;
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
      typeof value === "object" ? JSON.stringify(value, null, 2) : value;
    row.append(keyCell, valueCell);
    resultBody.appendChild(row);
  }
}
