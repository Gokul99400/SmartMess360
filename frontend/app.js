const HEALTH_ENDPOINT = "http://localhost:8000/api/v1/health";
const REQUEST_TIMEOUT_MS = 5000;

const elements = {
  recheckBtn: document.getElementById("recheck-btn"),
  lastChecked: document.getElementById("last-checked"),
  apiVersion: document.getElementById("api-version"),
  frontendBadge: document.getElementById("frontend-badge"),
  frontendDetail: document.getElementById("frontend-detail"),
  backendBadge: document.getElementById("backend-badge"),
  backendDetail: document.getElementById("backend-detail"),
  databaseBadge: document.getElementById("database-badge"),
  databaseDetail: document.getElementById("database-detail"),
  latencyValue: document.getElementById("latency-value"),
  payloadValue: document.getElementById("payload-value"),
};

function setBadge(badgeEl, state, label) {
  badgeEl.className = `badge badge-${state}`;
  const labelSpan = badgeEl.querySelector("span:last-child");
  if (labelSpan) {
    labelSpan.textContent = label;
  }
}

function setLoadingState(isLoading) {
  elements.recheckBtn.disabled = isLoading;
  elements.recheckBtn.classList.toggle("is-loading", isLoading);
}

function formatTimestamp(date) {
  return date.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

async function checkHealth() {
  setLoadingState(true);
  setBadge(elements.frontendBadge, "ok", "Online");
  elements.frontendDetail.textContent = `Origin ${window.location.origin} active.`;
  setBadge(elements.backendBadge, "checking", "Checking");
  elements.backendDetail.textContent = `Pinging ${HEALTH_ENDPOINT}…`;
  setBadge(elements.databaseBadge, "checking", "Checking");
  elements.databaseDetail.textContent =
    "Awaiting SELECT 1 verification from backend…";

  const controller = new AbortController();
  const timeoutId = window.setTimeout(
    () => controller.abort(),
    REQUEST_TIMEOUT_MS
  );
  const startedAt = performance.now();

  try {
    const response = await fetch(HEALTH_ENDPOINT, {
      method: "GET",
      headers: { Accept: "application/json" },
      cache: "no-store",
      signal: controller.signal,
    });

    const elapsedMs = Math.round(performance.now() - startedAt);
    elements.latencyValue.textContent = `${elapsedMs} ms`;

    let data = null;
    try {
      data = await response.json();
    } catch {
      data = null;
    }

    elements.payloadValue.textContent = data
      ? JSON.stringify(data)
      : `HTTP ${response.status}`;

    if (data?.version) {
      elements.apiVersion.textContent = `v${data.version}`;
    }

    if (response.ok && data?.status === "ok") {
      setBadge(elements.backendBadge, "ok", "Connected");
      elements.backendDetail.textContent = `FastAPI responded HTTP ${response.status} in ${elapsedMs} ms.`;
    } else {
      setBadge(elements.backendBadge, "error", `HTTP ${response.status}`);
      elements.backendDetail.textContent =
        "FastAPI responded, but health check reported a degraded state.";
    }

    if (data?.database === "connected") {
      setBadge(elements.databaseBadge, "ok", "Connected");
      elements.databaseDetail.textContent =
        "PostgreSQL 16 responded to SELECT 1.";
    } else {
      setBadge(elements.databaseBadge, "error", "Disconnected");
      elements.databaseDetail.textContent =
        "PostgreSQL database is unreachable or failed SELECT 1.";
    }
  } catch (error) {
    const elapsedMs = Math.round(performance.now() - startedAt);
    elements.latencyValue.textContent = `${elapsedMs} ms`;
    elements.payloadValue.textContent =
      error.name === "AbortError" ? "Request timed out" : "Network error";

    setBadge(elements.backendBadge, "error", "Unreachable");
    elements.backendDetail.textContent =
      error.name === "AbortError"
        ? `Timed out after ${REQUEST_TIMEOUT_MS} ms waiting for FastAPI.`
        : "Unable to reach FastAPI at http://localhost:8000. Ensure uvicorn is running.";

    setBadge(elements.databaseBadge, "error", "Unknown");
    elements.databaseDetail.textContent =
      "Cannot verify PostgreSQL while FastAPI backend is unreachable.";
  } finally {
    window.clearTimeout(timeoutId);
    elements.lastChecked.textContent = `Last checked at ${formatTimestamp(
      new Date()
    )}`;
    setLoadingState(false);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  elements.recheckBtn.addEventListener("click", checkHealth);
  checkHealth();
});
