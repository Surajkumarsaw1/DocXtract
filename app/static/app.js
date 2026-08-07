const form = document.getElementById("upload-form");
const statusEl = document.getElementById("status");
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

const POLL_INTERVAL_MS = 3000;

bulkToggle.addEventListener("change", () => {
  fileInput.multiple = bulkToggle.checked;
  fileInput.value = "";
  fileInputLabel.textContent = bulkToggle.checked ? "Documents" : "Document";
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  resetResults();

  const fieldsInput = document.getElementById("fields-input");
  const exampleFileInput = document.getElementById("example-file-input");
  const exampleOutputInput = document.getElementById("example-output-input");

  const body = new FormData();
  const files = Array.from(fileInput.files);

  if (bulkToggle.checked) {
    if (files.length === 0) {
      setStatus("Choose at least one file.");
      return;
    }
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

  setStatus("Uploading...");

  const endpoint = bulkToggle.checked ? "/api/v1/extract/bulk" : "/api/v1/extract";
  const response = await fetch(endpoint, { method: "POST", body });
  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    setStatus(`Error: ${err.error || response.statusText}`);
    return;
  }

  const data = await response.json();

  if (bulkToggle.checked) {
    setStatus(`Queued ${data.job_ids.length} file(s), waiting for extraction...`);
    pollBulk(data.job_ids);
  } else {
    setStatus("Queued, waiting for extraction...");
    poll(data.job_id);
  }
});

function resetResults() {
  resultContainer.hidden = true;
  resultToolbar.hidden = true;
  bulkStatusList.hidden = true;
  bulkStatusList.innerHTML = "";
  resultHead.innerHTML = "";
  resultBody.innerHTML = "";
}

function setStatus(text) {
  statusEl.hidden = false;
  statusEl.textContent = text;
}

async function poll(jobId) {
  const response = await fetch(`/api/v1/extract/${jobId}`);
  const data = await response.json();

  if (data.status === "done") {
    setStatus(`Done (model: ${data.model_used})`);
    renderResult(data.result);
    showDownloadButton(`/api/v1/extract/${jobId}/csv`);
    return;
  }

  if (data.status === "failed") {
    setStatus(`Failed: ${data.error || "unknown error"}`);
    return;
  }

  setStatus(`Status: ${data.status}`);
  setTimeout(() => poll(jobId), POLL_INTERVAL_MS);
}

async function pollBulk(jobIds) {
  bulkStatusList.hidden = false;
  const rowsByJobId = new Map();
  const listItems = new Map();

  for (const jobId of jobIds) {
    const li = document.createElement("li");
    li.textContent = `${jobId}: queued`;
    bulkStatusList.appendChild(li);
    listItems.set(jobId, li);
  }

  const pending = new Set(jobIds);

  async function tick() {
    for (const jobId of Array.from(pending)) {
      const response = await fetch(`/api/v1/extract/${jobId}`);
      const data = await response.json();
      const li = listItems.get(jobId);

      if (data.status === "done") {
        li.textContent = `${jobId}: done`;
        rowsByJobId.set(jobId, data.result);
        pending.delete(jobId);
      } else if (data.status === "failed") {
        li.textContent = `${jobId}: failed — ${data.error || "unknown error"}`;
        pending.delete(jobId);
      } else {
        li.textContent = `${jobId}: ${data.status}`;
      }
    }

    if (pending.size > 0) {
      setTimeout(tick, POLL_INTERVAL_MS);
    } else {
      const doneCount = rowsByJobId.size;
      setStatus(`Done: ${doneCount}/${jobIds.length} succeeded`);
      if (doneCount > 0) {
        renderBulkResults(rowsByJobId);
        showDownloadButton(`/api/v1/extract/csv?job_ids=${jobIds.join(",")}`);
      }
    }
  }

  tick();
}

function showDownloadButton(url) {
  resultToolbar.hidden = false;
  downloadCsvBtn.onclick = () => {
    window.location.href = url;
  };
}

function renderResult(result) {
  resultContainer.hidden = false;

  if (Array.isArray(result.rows)) {
    renderRowsTable(result.rows);
  } else {
    renderKeyValueTable(result);
  }
}

function renderBulkResults(rowsByJobId) {
  resultContainer.hidden = false;

  const allRows = [];
  for (const [jobId, result] of rowsByJobId) {
    const rows = Array.isArray(result.rows) ? result.rows : flattenKeyValueResult(result);
    for (const row of rows) {
      allRows.push({ job_id: jobId, ...row });
    }
  }
  renderRowsTable(allRows);
}

function flattenKeyValueResult(result) {
  const { line_items, ...header } = result;
  if (Array.isArray(line_items) && line_items.length > 0) {
    return line_items.map((item) => ({ ...header, ...item }));
  }
  return [header];
}

function renderRowsTable(rows) {
  if (rows.length === 0) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.textContent = "No rows extracted.";
    row.appendChild(cell);
    resultBody.appendChild(row);
    return;
  }

  const columns = [];
  const seen = new Set();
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

function renderKeyValueTable(result) {
  for (const [key, value] of Object.entries(result)) {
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
