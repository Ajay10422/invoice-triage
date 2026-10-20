/**
 * AI Document ETL Pipeline — Frontend Application
 * Vanilla JS, no build step, no dependencies.
 * Calls the Status Agent REST API to upload, poll, and display results.
 */

// ── Configuration ────────────────────────────────────────────────────────────
const API_BASE = (() => {
  if (window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1") {
    return "http://localhost:7071/api";
  }
  return "/api"; // same origin when hosted on Azure Static Web Apps or blob $web
})();

const POLL_INTERVAL_MS = 3000;
const CHARTS_POLL_INTERVAL_MS = 5000;
const TERMINAL_STATUSES = new Set(["COMPLETED", "FAILED", "FAILED_VALIDATION"]);
const STAGE_ORDER = ["STARTED", "EXTRACT", "TRANSFORM", "VALIDATE", "SAVE", "COMPLETED"];

// ── State ────────────────────────────────────────────────────────────────────
let selectedFile = null;
let pollTimer    = null;
let chartTimer   = null;
let currentRunId = null;

// ── DOM refs ─────────────────────────────────────────────────────────────────
const $ = id => document.getElementById(id);

const dropZone        = $("drop-zone");
const fileInput       = $("file-input");
const selectedFileDiv = $("selected-file");
const fileNameText    = $("file-name");
const clearFileBtn    = $("clear-file");
const promptInput     = $("prompt-input");
const submitBtn       = $("submit-btn");
const submitLabel     = $("submit-label");
const submitSpinner   = $("submit-spinner");
const uploadError     = $("upload-error");

const uploadSection   = $("upload-section");
const progressSection = $("progress-section");
const resultsSection  = $("results-section");

const runIdBadge      = $("run-id-badge");
const statusDetail    = $("status-detail");
const failedBanner    = $("failed-banner");
const failedReason    = $("failed-reason");
const retryBtn        = $("retry-btn");

const reportSummary   = $("report-summary");
const rulesBody       = $("rules-body");
const rulesTable      = $("rules-table");
const chartsLoading   = $("charts-loading");
const chartsGrid      = $("charts-grid");
const chartsEmpty     = $("charts-empty");
const newRunBtn       = $("new-run-btn");

// ── Drag-and-drop ─────────────────────────────────────────────────────────────
dropZone.addEventListener("click",  () => fileInput.click());
dropZone.addEventListener("keydown", e => {
  if (e.key === "Enter" || e.key === " ") fileInput.click();
});

dropZone.addEventListener("dragover", e => {
  e.preventDefault();
  dropZone.classList.add("drag-over");
});
dropZone.addEventListener("dragleave", () => dropZone.classList.remove("drag-over"));
dropZone.addEventListener("drop", e => {
  e.preventDefault();
  dropZone.classList.remove("drag-over");
  const files = e.dataTransfer?.files;
  if (files && files.length > 0) setSelectedFile(files[0]);
});

fileInput.addEventListener("change", () => {
  if (fileInput.files.length > 0) setSelectedFile(fileInput.files[0]);
});

clearFileBtn.addEventListener("click", clearFile);

function setSelectedFile(file) {
  selectedFile           = file;
  fileNameText.textContent = file.name;
  selectedFileDiv.hidden = false;
  dropZone.hidden        = true;
  submitBtn.disabled     = false;
  hide(uploadError);
}

function clearFile() {
  selectedFile           = null;
  fileInput.value        = "";
  selectedFileDiv.hidden = true;
  dropZone.hidden        = false;
  submitBtn.disabled     = true;
}

// ── Submit ────────────────────────────────────────────────────────────────────
submitBtn.addEventListener("click", handleSubmit);

async function handleSubmit() {
  if (!selectedFile) return;

  setSubmitLoading(true);
  hide(uploadError);

  const formData = new FormData();
  formData.append("file", selectedFile, selectedFile.name);
  formData.append("prompt",
    promptInput.value.trim() || "Extract, clean, and validate this invoice data."
  );

  try {
    const resp = await fetch(`${API_BASE}/runs`, { method: "POST", body: formData });

    if (!resp.ok) {
      const err = await resp.json().catch(() => ({ error: `HTTP ${resp.status}` }));
      throw new Error(err.error || `HTTP ${resp.status}`);
    }

    const data = await resp.json();
    currentRunId = data.run_id;

    showSection(progressSection);
    hideSection(uploadSection);
    runIdBadge.textContent = `Run: ${currentRunId.slice(0, 8)}…`;

    startPolling(currentRunId);

  } catch (err) {
    showAlert(uploadError, `Upload failed: ${err.message}`);
    setSubmitLoading(false);
  }
}

function setSubmitLoading(loading) {
  submitBtn.disabled    = loading;
  submitLabel.textContent = loading ? "Uploading…" : "Start Pipeline";
  submitSpinner.hidden  = !loading;
}

// ── Polling ───────────────────────────────────────────────────────────────────
function startPolling(runId) {
  stopPolling();
  pollStatus(runId); // immediate first hit
  pollTimer = setInterval(() => pollStatus(runId), POLL_INTERVAL_MS);
}

function stopPolling() {
  if (pollTimer)  { clearInterval(pollTimer);  pollTimer  = null; }
  if (chartTimer) { clearInterval(chartTimer); chartTimer = null; }
}

async function pollStatus(runId) {
  try {
    const resp = await fetch(`${API_BASE}/runs/${runId}`);
    if (!resp.ok) return; // transient 404 while run is being created

    const state = await resp.json();
    updateStageUI(state);

    if (TERMINAL_STATUSES.has(state.status)) {
      stopPolling();
      handleTerminal(state);
    }
  } catch (_) {
    // network hiccup — keep polling
  }
}

// ── Stage progress UI ─────────────────────────────────────────────────────────
function updateStageUI(state) {
  const currentStatus = state.status || "STARTED";
  const currentIdx    = STAGE_ORDER.indexOf(currentStatus);

  STAGE_ORDER.forEach((stage, idx) => {
    const el = $(`stage-${stage}`);
    if (!el) return;
    el.classList.remove("stage-done", "stage-active", "stage-pending");

    if (idx < currentIdx) {
      el.classList.add("stage-done");
    } else if (idx === currentIdx) {
      el.classList.add("stage-active");
    } else {
      el.classList.add("stage-pending");
    }
  });

  // Detail line
  const parts = [];
  if (state.rows_detected)   parts.push(`${state.rows_detected.toLocaleString()} rows detected`);
  if (state.rows_after_dedup && state.rows_after_dedup !== state.rows_detected)
    parts.push(`${state.rows_after_dedup.toLocaleString()} after deduplication`);
  if (state.pass_rate)
    parts.push(`${(state.pass_rate * 100).toFixed(1)}% pass rate`);

  statusDetail.textContent = parts.join(" · ");
}

// ── Terminal state handler ────────────────────────────────────────────────────
async function handleTerminal(state) {
  if (state.status === "COMPLETED") {
    await showResults(state);
  } else {
    // FAILED or FAILED_VALIDATION
    failedReason.textContent = state.error_message || state.status;
    show(failedBanner);
  }
}

async function showResults(state) {
  showSection(resultsSection);

  // 1. Validation report
  await loadReport(currentRunId);

  // 2. Charts — may still be generating; poll until available
  chartsLoading.hidden = false;
  chartsGrid.hidden    = true;
  chartsEmpty.hidden   = true;
  await tryLoadCharts(currentRunId, state.charts_generated || 0);
}

// ── Validation report ─────────────────────────────────────────────────────────
async function loadReport(runId) {
  try {
    const resp = await fetch(`${API_BASE}/runs/${runId}/report`);
    if (!resp.ok) return;

    const report = await resp.json();
    renderReport(report);
  } catch (_) {
    reportSummary.textContent = "Validation report unavailable.";
  }
}

function renderReport(report) {
  const passed  = report.passed  ?? 0;
  const total   = report.total_rows ?? 0;
  const failed  = report.failed  ?? 0;
  const rate    = report.pass_rate != null ? (report.pass_rate * 100).toFixed(1) : "—";
  const dups    = report.duplicate_invoices_found ?? 0;

  reportSummary.innerHTML = `
    <div class="stat-grid">
      <div class="stat stat-good">
        <span class="stat-value">${passed.toLocaleString()}</span>
        <span class="stat-label">Passed</span>
      </div>
      <div class="stat stat-bad">
        <span class="stat-value">${failed.toLocaleString()}</span>
        <span class="stat-label">Failed</span>
      </div>
      <div class="stat">
        <span class="stat-value">${total.toLocaleString()}</span>
        <span class="stat-label">Total Rows</span>
      </div>
      <div class="stat ${parseFloat(rate) >= 80 ? "stat-good" : "stat-warn"}">
        <span class="stat-value">${rate}%</span>
        <span class="stat-label">Pass Rate</span>
      </div>
      ${dups > 0 ? `<div class="stat stat-warn">
        <span class="stat-value">${dups}</span>
        <span class="stat-label">Duplicates</span>
      </div>` : ""}
    </div>
  `;

  const rules = report.rule_details || [];
  if (rules.length > 0) {
    rulesBody.innerHTML = rules.map(r => `
      <tr class="${r.failures > 0 ? "row-fail" : "row-ok"}">
        <td>${esc(r.rule_name)}</td>
        <td><code>${esc(r.rule_type)}</code></td>
        <td><code>${esc(r.column)}</code></td>
        <td>${r.failures > 0 ? `<span class="badge badge-fail">${r.failures}</span>` : '<span class="badge badge-ok">0</span>'}</td>
      </tr>
    `).join("");
    rulesTable.hidden = false;
  }
}

// ── Charts ────────────────────────────────────────────────────────────────────
async function tryLoadCharts(runId, expectedCount) {
  let attempts = 0;
  const maxAttempts = 20; // up to ~100s

  const attempt = async () => {
    attempts++;
    try {
      const resp = await fetch(`${API_BASE}/runs/${runId}/charts`);
      if (!resp.ok) throw new Error("not ready");

      const manifest = await resp.json();
      const charts = manifest.charts || [];

      if (charts.length > 0) {
        clearInterval(chartTimer);
        chartTimer = null;
        renderCharts(charts);
        return;
      }
    } catch (_) {}

    if (attempts >= maxAttempts) {
      clearInterval(chartTimer);
      chartTimer = null;
      chartsLoading.hidden = true;
      chartsEmpty.hidden   = expectedCount > 0; // show empty only if we expected charts
    }
  };

  await attempt();
  if (!chartsGrid.hidden) return; // already rendered
  chartTimer = setInterval(attempt, CHARTS_POLL_INTERVAL_MS);
}

function renderCharts(charts) {
  chartsLoading.hidden = true;
  chartsGrid.innerHTML = "";

  charts.forEach(chart => {
    const card = document.createElement("div");
    card.className = "chart-card";

    const title = document.createElement("h4");
    title.className = "chart-title";
    title.textContent = chart.title || "Chart";

    const viewer = document.createElement("div");
    viewer.className = "chart-viewer";

    if (chart.html_url) {
      // Interactive plotly HTML in a sandboxed iframe
      const iframe = document.createElement("iframe");
      iframe.src             = chart.html_url;
      iframe.title           = chart.title || "Chart";
      iframe.className       = "chart-iframe";
      iframe.loading         = "lazy";
      iframe.sandbox         = "allow-scripts allow-same-origin";
      viewer.appendChild(iframe);
    } else if (chart.png_url) {
      const img = document.createElement("img");
      img.src       = chart.png_url;
      img.alt       = chart.title || "Chart";
      img.className = "chart-img";
      viewer.appendChild(img);
    } else {
      viewer.textContent = "Chart unavailable";
    }

    // Download links
    const links = document.createElement("div");
    links.className = "chart-links";
    if (chart.html_url) {
      links.innerHTML += `<a href="${esc(chart.html_url)}" target="_blank" rel="noopener" class="link-small">Open interactive &#8599;</a>`;
    }
    if (chart.png_url) {
      links.innerHTML += `<a href="${esc(chart.png_url)}" download class="link-small">Download PNG &#8595;</a>`;
    }

    card.appendChild(title);
    card.appendChild(viewer);
    card.appendChild(links);
    chartsGrid.appendChild(card);
  });

  chartsGrid.hidden = false;
}

// ── Reset / retry ─────────────────────────────────────────────────────────────
retryBtn.addEventListener("click", resetToUpload);
newRunBtn.addEventListener("click", resetToUpload);

function resetToUpload() {
  stopPolling();
  currentRunId = null;

  // Reset form
  clearFile();
  promptInput.value = "";
  setSubmitLoading(false);
  hide(uploadError);

  // Reset stages
  STAGE_ORDER.forEach(stage => {
    const el = $(`stage-${stage}`);
    if (el) el.classList.remove("stage-done", "stage-active", "stage-pending");
  });
  statusDetail.textContent = "";
  hide(failedBanner);

  // Reset results
  reportSummary.innerHTML = "";
  rulesBody.innerHTML = "";
  rulesTable.hidden = true;
  chartsGrid.innerHTML = "";
  chartsGrid.hidden = true;
  chartsLoading.hidden = false;
  chartsEmpty.hidden = true;

  hideSection(progressSection);
  hideSection(resultsSection);
  showSection(uploadSection);
}

// ── Utility helpers ───────────────────────────────────────────────────────────
function show(el)          { el.hidden = false; }
function hide(el)          { el.hidden = true;  }
function showSection(el)   { el.hidden = false; el.scrollIntoView({ behavior: "smooth", block: "start" }); }
function hideSection(el)   { el.hidden = true;  }
function showAlert(el, msg){ el.textContent = msg; el.hidden = false; }
function esc(str)          { return String(str).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;"); }
