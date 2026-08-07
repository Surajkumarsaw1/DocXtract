const form = document.getElementById("upload-form");
const statusEl = document.getElementById("status");
const resultContainer = document.getElementById("result-container");
const resultTable = document.getElementById("result-table");
const resultHead = resultTable.querySelector("thead");
const resultBody = resultTable.querySelector("tbody");

const POLL_INTERVAL_MS = 3000;

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  resultContainer.hidden = true;
  resultHead.innerHTML = "";
  resultBody.innerHTML = "";

  const fileInput = document.getElementById("file-input");
  const fieldsInput = document.getElementById("fields-input");
  const exampleFileInput = document.getElementById("example-file-input");
  const exampleOutputInput = document.getElementById("example-output-input");

  const body = new FormData();
  body.append("file", fileInput.files[0]);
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

  const response = await fetch("/api/v1/extract", { method: "POST", body });
  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    setStatus(`Error: ${err.error || response.statusText}`);
    return;
  }

  const { job_id } = await response.json();
  setStatus("Queued, waiting for extraction...");
  poll(job_id);
});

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
    return;
  }

  if (data.status === "failed") {
    setStatus(`Failed: ${data.error || "unknown error"}`);
    return;
  }

  setStatus(`Status: ${data.status}`);
  setTimeout(() => poll(jobId), POLL_INTERVAL_MS);
}

function renderResult(result) {
  resultContainer.hidden = false;

  if (Array.isArray(result.rows)) {
    renderRowsTable(result.rows);
  } else {
    renderKeyValueTable(result);
  }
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

  const columns = Object.keys(rows[0]);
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
      cell.textContent = rowData[col] ?? "";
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
