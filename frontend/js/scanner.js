(() => {
  const api = window.SmartMessAPI;
  const ui = window.SmartMessUI;

  const ZXING_BROWSER_ESM_URL =
    "https://cdn.jsdelivr.net/npm/@zxing/browser@0.1.5/+esm";
  const ZXING_LIBRARY_ESM_URL =
    "https://cdn.jsdelivr.net/npm/@zxing/library@0.21.0/+esm";
  const SCAN_INTERVAL_MS = 150;
  const SCAN_COOLDOWN_MS = 1800;
  const TARGET_FORMATS = [
    "code_128",
    "code_39",
    "ean_13",
    "ean_8",
    "itf",
    "upc_a",
    "qr_code",
  ];

  let initialized = false;
  let selectedDirection = "ENTRY";
  let activeSessions = [];
  let isScanningCamera = false;
  let isProcessingScan = false;
  let isTickRunning = false;
  let scanIntervalId = null;
  let mediaStream = null;
  let torchEnabled = false;
  let tickCount = 0;
  let lastScanKey = "";
  let lastScanTime = 0;
  let lastDecodedText = "";
  let nativeDetector = null;
  let zxingReader = null;
  let zxingBarcodeFormat = null;
  let zxingNotFoundErr = null;
  let cropCanvas = null;
  let fullCanvas = null;

  const dom = {};

  function cacheDom() {
    dom.alert = document.getElementById("scanner-alert");
    dom.sessionSelect = document.getElementById("scanner-session-select");
    dom.refreshBtn = document.getElementById("scanner-refresh-btn");
    dom.occupancyBadge = document.getElementById("scanner-occupancy-badge");
    dom.occupancyText = document.getElementById("scanner-occupancy-text");
    dom.availableText = document.getElementById("scanner-available-text");

    dom.dirEntryBtn = document.getElementById("dir-entry-btn");
    dom.dirExitBtn = document.getElementById("dir-exit-btn");
    dom.dirHint = document.getElementById("scanner-direction-hint");

    dom.cameraToggleBtn = document.getElementById("camera-toggle-btn");
    dom.cameraTorchBtn = document.getElementById("camera-torch-btn");
    dom.cameraStatus = document.getElementById("camera-status-text");
    dom.cameraReadOnlyToggle = document.getElementById("camera-readonly-toggle");
    dom.cameraDeviceWrap = document.getElementById("camera-device-wrap");
    dom.cameraDeviceSelect = document.getElementById("camera-device-select");
    dom.cameraWrap = document.getElementById("scanner-viewfinder");
    dom.cameraFeedback = document.getElementById("camera-live-feedback");
    dom.decodedBanner = document.getElementById("decoded-barcode-banner");
    dom.decodedValue = document.getElementById("decoded-barcode-value");
    dom.decodedFormat = document.getElementById("decoded-barcode-format");
    dom.decodedEngine = document.getElementById("decoded-barcode-engine");
    dom.copyDecodedBtn = document.getElementById("copy-decoded-btn");
    dom.fillDecodedBtn = document.getElementById("fill-decoded-btn");
    dom.videoEl = document.getElementById("scanner-video");

    dom.manualForm = document.getElementById("manual-scan-form");
    dom.manualInput = document.getElementById("manual-barcode-input");
    dom.manualSubmitBtn = document.getElementById("manual-scan-submit");

    dom.resultCard = document.getElementById("scan-result-card");
    dom.resultIcon = document.getElementById("scan-result-icon");
    dom.resultHeading = document.getElementById("scan-result-heading");
    dom.resultCode = document.getElementById("scan-result-code");
    dom.resultMessage = document.getElementById("scan-result-message");
    dom.resultStudent = document.getElementById("scan-result-student");
    dom.resultCategory = document.getElementById("scan-result-category");
    dom.resultOccupancy = document.getElementById("scan-result-occupancy");

    dom.recentBody = document.getElementById("recent-scans-body");
  }

  function setDirection(direction) {
    selectedDirection = direction;
    dom.dirEntryBtn.classList.toggle("is-selected-entry", direction === "ENTRY");
    dom.dirExitBtn.classList.toggle("is-selected-exit", direction === "EXIT");
    dom.dirEntryBtn.setAttribute("aria-pressed", String(direction === "ENTRY"));
    dom.dirExitBtn.setAttribute("aria-pressed", String(direction === "EXIT"));
    dom.dirHint.textContent =
      direction === "ENTRY"
        ? "Mode locked: ENTRY (approving entrance & incrementing occupancy)"
        : "Mode locked: EXIT (closing open visit & freeing capacity)";
    ui.hideAlert(dom.alert);
  }

  function updateOccupancyDisplay(occupancy, capacity, available) {
    dom.occupancyText.textContent = `${occupancy} / ${capacity}`;
    dom.availableText.textContent = `Available: ${available}`;
    if (occupancy >= capacity && capacity > 0) {
      dom.occupancyBadge.className = "badge badge-error";
    } else if (capacity > 0 && occupancy >= Math.floor(capacity * 0.85)) {
      dom.occupancyBadge.className = "badge badge-checking";
    } else {
      dom.occupancyBadge.className = "badge badge-ok";
    }
  }

  function renderRecentEvents(events) {
    if (!events || !events.length) {
      dom.recentBody.innerHTML =
        '<tr><td colspan="5" class="meta-text">No scans recorded for this session yet.</td></tr>';
      return;
    }

    dom.recentBody.innerHTML = events
      .map((ev) => {
        const badgeClass =
          ev.result === "APPROVED" ? "badge-ok" : "badge-error";
        const timeText = new Date(ev.timestamp).toLocaleTimeString([], {
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
        });
        return `
          <tr>
            <td>${ui.escapeHtml(ev.student_display || "Unknown Barcode")}</td>
            <td><strong>${ui.escapeHtml(ev.direction)}</strong></td>
            <td><span class="badge ${badgeClass}"><span class="dot"></span><span>${ui.escapeHtml(
              ev.result
            )}</span></span></td>
            <td><code>${ui.escapeHtml(ev.reason || "-")}</code></td>
            <td>${ui.escapeHtml(timeText)}</td>
          </tr>
        `;
      })
      .join("");
  }

  async function loadOccupancy() {
    const sessionId = dom.sessionSelect.value;
    if (!sessionId) {
      updateOccupancyDisplay(0, 0, 0);
      renderRecentEvents([]);
      return;
    }

    try {
      const data = await api.apiFetch(
        `/occupancy?meal_session_id=${encodeURIComponent(sessionId)}`,
        { method: "GET", auth: true }
      );
      updateOccupancyDisplay(data.occupancy, data.capacity, data.available);
      renderRecentEvents(data.recent_events);
    } catch (error) {
      ui.showAlert(dom.alert, error.message || "Failed to load occupancy.");
    }
  }

  async function loadActiveSessions() {
    const previousId = dom.sessionSelect.value;
    try {
      activeSessions = await api.apiFetch("/meals/active", {
        method: "GET",
        auth: true,
      });
      if (!activeSessions.length) {
        dom.sessionSelect.innerHTML =
          '<option value="">No open meal sessions available</option>';
        updateOccupancyDisplay(0, 0, 0);
        renderRecentEvents([]);
        return;
      }

      dom.sessionSelect.innerHTML = activeSessions
        .map((session) => {
          const start = String(session.start_time).slice(0, 5);
          const end = String(session.end_time).slice(0, 5);
          return `<option value="${ui.escapeHtml(session.id)}">${ui.escapeHtml(
            session.meal_type
          )} · ${ui.escapeHtml(session.date)} (${ui.escapeHtml(
            start
          )}–${ui.escapeHtml(end)})</option>`;
        })
        .join("");

      if (
        previousId &&
        activeSessions.some((session) => session.id === previousId)
      ) {
        dom.sessionSelect.value = previousId;
      }
      await loadOccupancy();
    } catch (error) {
      ui.showAlert(
        dom.alert,
        error.message || "Unable to load active meal sessions."
      );
    }
  }

  function renderScanResult(data) {
    const approved = data.result === "APPROVED";
    dom.resultCard.className = `scan-result-card ${
      approved ? "is-approved" : "is-rejected"
    }`;
    dom.resultCard.classList.remove("hidden");

    dom.resultIcon.innerHTML = approved
      ? '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M9.55 18 3.85 12.3l1.425-1.425L9.55 15.15l9.175-9.175L20.15 7.4z"/></svg>'
      : '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 17q.425 0 .713-.288T13 16t-.288-.712T12 15t-.712.288T11 16t.288.713T12 17m-1-4h2V7h-2zm1 9q-2.075 0-3.9-.788t-3.175-2.137T2.788 15.9T2 12t.788-3.9t2.137-3.175T8.1 2.788T12 2t3.9.788t3.175 2.137T21.213 8.1T22 12t-.788 3.9t-2.137 3.175t-3.175 2.138T12 22"/></svg>';

    dom.resultHeading.textContent = `${data.result} · ${data.direction}`;
    dom.resultCode.textContent = data.reason_code;
    dom.resultMessage.textContent = data.message;
    dom.resultStudent.textContent = data.student_display || "Unidentified";
    dom.resultCategory.textContent = data.category || "N/A";
    dom.resultOccupancy.textContent = `${data.occupancy} / ${data.capacity}`;
  }

  function showDecodedBarcode(
    rawText,
    formatLabel,
    engineLabel,
    readOnlyMode = false
  ) {
    lastDecodedText = rawText;
    if (dom.decodedBanner) {
      dom.decodedValue.textContent = rawText;
      if (dom.decodedFormat) {
        dom.decodedFormat.textContent = formatLabel || "UNKNOWN";
      }
      dom.decodedEngine.textContent = readOnlyMode
        ? `${engineLabel} · Read-Only`
        : engineLabel;
      dom.decodedBanner.classList.remove("hidden");
    }
    if (dom.manualInput) {
      dom.manualInput.value = rawText;
    }
    if (dom.cameraFeedback) {
      dom.cameraFeedback.textContent = `Detected barcode (${formatLabel || "BARCODE"}): ${rawText}`;
    }
  }

  async function submitScan(rawBarcode, source = "manual") {
    ui.hideAlert(dom.alert);

    const sessionId = dom.sessionSelect.value;
    if (!sessionId) {
      ui.showAlert(
        dom.alert,
        "No open meal session selected. Open a meal session first."
      );
      return;
    }

    if (!selectedDirection) {
      ui.showAlert(
        dom.alert,
        "Select ENTRY or EXIT direction before scanning a barcode."
      );
      return;
    }

    const trimmedBarcode = String(rawBarcode ?? "").trim();
    if (!trimmedBarcode) {
      ui.showAlert(dom.alert, "Enter or scan a non-empty barcode.");
      return;
    }

    if (isProcessingScan) {
      return;
    }

    isProcessingScan = true;
    if (source === "manual") {
      ui.setButtonLoading(dom.manualSubmitBtn, true);
    }

    try {
      const requestId =
        window.crypto && window.crypto.randomUUID
          ? window.crypto.randomUUID()
          : `scan-${Date.now()}`;
      const result = await api.apiFetch("/scans/process", {
        method: "POST",
        auth: true,
        body: {
          barcode_value: trimmedBarcode,
          meal_session_id: sessionId,
          direction: selectedDirection,
          device_request_id: requestId,
        },
      });
      renderScanResult(result);
      await loadOccupancy();
      if (source === "manual") {
        dom.manualInput.value = "";
        dom.manualInput.focus();
      }
    } catch (error) {
      ui.showAlert(dom.alert, error.message || "Scan processing failed.");
    } finally {
      isProcessingScan = false;
      if (source === "manual") {
        ui.setButtonLoading(dom.manualSubmitBtn, false);
      }
    }
  }

  async function initEngines() {
    if (!nativeDetector && "BarcodeDetector" in window) {
      try {
        let supported = TARGET_FORMATS;
        if (typeof window.BarcodeDetector.getSupportedFormats === "function") {
          const browserFormats =
            await window.BarcodeDetector.getSupportedFormats();
          supported = TARGET_FORMATS.filter((fmt) =>
            browserFormats.includes(fmt)
          );
        }
        if (supported.length > 0) {
          nativeDetector = new window.BarcodeDetector({ formats: supported });
        }
      } catch {
        nativeDetector = null;
      }
    }

    if (!zxingReader) {
      try {
        const [zxingBrowser, zxingLib] = await Promise.all([
          import(ZXING_BROWSER_ESM_URL),
          import(ZXING_LIBRARY_ESM_URL),
        ]);
        const { BrowserMultiFormatReader } = zxingBrowser;
        const { BarcodeFormat, DecodeHintType, NotFoundException } = zxingLib;

        const hints = new Map();
        hints.set(DecodeHintType.TRY_HARDER, true);
        hints.set(DecodeHintType.POSSIBLE_FORMATS, [
          BarcodeFormat.CODE_128,
          BarcodeFormat.CODE_39,
          BarcodeFormat.EAN_13,
          BarcodeFormat.EAN_8,
          BarcodeFormat.ITF,
          BarcodeFormat.UPC_A,
          BarcodeFormat.QR_CODE,
        ]);

        zxingReader = new BrowserMultiFormatReader(hints);
        zxingBarcodeFormat = BarcodeFormat;
        zxingNotFoundErr = NotFoundException;
      } catch {
        zxingReader = null;
      }
    }

    if (!nativeDetector && !zxingReader) {
      throw new Error(
        "Neither native BarcodeDetector nor ZXing fallback could be initialized."
      );
    }
  }

  function formatZxingFormat(result) {
    if (!result || typeof result.getBarcodeFormat !== "function") {
      return "BARCODE";
    }
    const code = result.getBarcodeFormat();
    if (zxingBarcodeFormat && zxingBarcodeFormat[code]) {
      return String(zxingBarcodeFormat[code]);
    }
    return "BARCODE";
  }

  function drawFrameToCanvas(canvas, sx, sy, sw, sh, mirrorX) {
    canvas.width = sw;
    canvas.height = sh;
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    if (!ctx) {
      return;
    }
    ctx.save();
    if (mirrorX) {
      ctx.translate(sw, 0);
      ctx.scale(-1, 1);
    }
    ctx.drawImage(dom.videoEl, sx, sy, sw, sh, 0, 0, sw, sh);
    ctx.restore();
  }

  function tryZxingDecode(canvas) {
    if (!zxingReader) {
      return null;
    }
    try {
      const result = zxingReader.decodeFromCanvas(canvas);
      const text = result && result.getText ? result.getText() : "";
      if (!text) {
        return null;
      }
      return { text, format: formatZxingFormat(result) };
    } catch (err) {
      const isMiss =
        (zxingNotFoundErr && err instanceof zxingNotFoundErr) ||
        (err &&
          (err.name === "NotFoundException" ||
            err.name === "NotFoundException2"));
      if (!isMiss) {
        return null;
      }
      return null;
    }
  }

  async function detectBarcodeFromVideoFrame() {
    const video = dom.videoEl;
    if (!video || video.readyState < 2 || !video.videoWidth || !video.videoHeight) {
      return null;
    }

    const mirrorPass = tickCount % 2 === 1;
    tickCount += 1;

    // 1. Primary: Chrome/Edge native BarcodeDetector directly on video element
    if (nativeDetector) {
      try {
        const hits = await nativeDetector.detect(video);
        if (hits && hits.length > 0 && hits[0].rawValue) {
          return {
            text: hits[0].rawValue,
            format: String(hits[0].format || "barcode").toUpperCase(),
            engine: "Native BarcodeDetector",
          };
        }
      } catch {
        // Ignore single-frame native detector errors and fall through to canvas.
      }
    }

    if (!cropCanvas) {
      cropCanvas = document.createElement("canvas");
    }
    if (!fullCanvas) {
      fullCanvas = document.createElement("canvas");
    }

    const vw = video.videoWidth;
    const vh = video.videoHeight;

    // Center reticle crop (middle 60% height x 88% width) keeps 1D bars crisp.
    const cw = Math.max(160, Math.floor(vw * 0.88));
    const ch = Math.max(120, Math.floor(vh * 0.6));
    const cx = Math.floor((vw - cw) / 2);
    const cy = Math.floor((vh - ch) / 2);

    drawFrameToCanvas(cropCanvas, cx, cy, cw, ch, mirrorPass);

    if (nativeDetector && mirrorPass) {
      try {
        const mirroredHits = await nativeDetector.detect(cropCanvas);
        if (mirroredHits && mirroredHits.length > 0 && mirroredHits[0].rawValue) {
          return {
            text: mirroredHits[0].rawValue,
            format: String(mirroredHits[0].format || "barcode").toUpperCase(),
            engine: "Native BarcodeDetector (Mirrored)",
          };
        }
      } catch {
        // Continue to ZXing fallback.
      }
    }

    // 2. Fallback: ZXing on center-cropped offscreen canvas (normal + mirrored alternate ticks)
    const cropHit = tryZxingDecode(cropCanvas);
    if (cropHit) {
      return {
        text: cropHit.text,
        format: cropHit.format,
        engine: mirrorPass ? "ZXing Canvas (Mirrored Crop)" : "ZXing Canvas (Crop)",
      };
    }

    // Full-frame fallback when barcode is held closer or slightly outside center box.
    drawFrameToCanvas(fullCanvas, 0, 0, vw, vh, mirrorPass);
    const fullHit = tryZxingDecode(fullCanvas);
    if (fullHit) {
      return {
        text: fullHit.text,
        format: fullHit.format,
        engine: mirrorPass ? "ZXing Canvas (Mirrored Full)" : "ZXing Canvas (Full)",
      };
    }

    return null;
  }

  async function runScanTick() {
    if (!isScanningCamera || isTickRunning || isProcessingScan) {
      return;
    }

    isTickRunning = true;
    try {
      const detected = await detectBarcodeFromVideoFrame();
      if (!detected || !detected.text) {
        return;
      }

      const rawText = detected.text.trim();
      if (!rawText) {
        return;
      }

      const readOnly = Boolean(
        dom.cameraReadOnlyToggle && dom.cameraReadOnlyToggle.checked
      );
      const sessionId = dom.sessionSelect.value || "readonly";
      const dedupeKey = `${sessionId}:${selectedDirection}:${readOnly}:${rawText}`;
      const now = Date.now();
      if (dedupeKey === lastScanKey && now - lastScanTime < SCAN_COOLDOWN_MS) {
        return;
      }

      lastScanKey = dedupeKey;
      lastScanTime = now;

      showDecodedBarcode(rawText, detected.format, detected.engine, readOnly);

      if (!readOnly) {
        await submitScan(rawText, "camera");
      }
    } finally {
      isTickRunning = false;
    }
  }

  function updateTorchButtonUi() {
    if (!dom.cameraTorchBtn) {
      return;
    }
    dom.cameraTorchBtn.textContent = torchEnabled
      ? "Flashlight: On"
      : "Flashlight: Off";
    dom.cameraTorchBtn.setAttribute("aria-pressed", String(torchEnabled));
    dom.cameraTorchBtn.classList.toggle("is-torch-on", torchEnabled);
  }

  async function configureTrackCapabilities(stream) {
    torchEnabled = false;
    if (dom.cameraTorchBtn) {
      dom.cameraTorchBtn.classList.add("hidden");
    }

    const track = stream.getVideoTracks()[0];
    if (!track) {
      return;
    }

    const capabilities =
      typeof track.getCapabilities === "function" ? track.getCapabilities() : {};

    if (
      Array.isArray(capabilities.focusMode) &&
      capabilities.focusMode.includes("continuous")
    ) {
      try {
        await track.applyConstraints({
          advanced: [{ focusMode: "continuous" }],
        });
      } catch {
        // Ignore if device rejects continuous focus constraint.
      }
    }

    if (capabilities.torch && dom.cameraTorchBtn) {
      updateTorchButtonUi();
      dom.cameraTorchBtn.classList.remove("hidden");
    }
  }

  async function populateCameraDeviceSelector(activeStream) {
    if (
      !dom.cameraDeviceSelect ||
      !dom.cameraDeviceWrap ||
      !navigator.mediaDevices ||
      typeof navigator.mediaDevices.enumerateDevices !== "function"
    ) {
      return;
    }

    try {
      const allDevices = await navigator.mediaDevices.enumerateDevices();
      const videoDevices = allDevices.filter(
        (device) => device.kind === "videoinput"
      );
      if (!videoDevices.length) {
        dom.cameraDeviceWrap.classList.add("hidden");
        return;
      }

      const activeTrack = activeStream.getVideoTracks()[0];
      const activeDeviceId =
        activeTrack && typeof activeTrack.getSettings === "function"
          ? activeTrack.getSettings().deviceId
          : "";

      dom.cameraDeviceSelect.innerHTML = videoDevices
        .map((device, index) => {
          const label = device.label || `Camera ${index + 1}`;
          return `<option value="${ui.escapeHtml(device.deviceId)}">${ui.escapeHtml(
            label
          )}</option>`;
        })
        .join("");

      if (
        activeDeviceId &&
        videoDevices.some((device) => device.deviceId === activeDeviceId)
      ) {
        dom.cameraDeviceSelect.value = activeDeviceId;
      }

      dom.cameraDeviceWrap.classList.remove("hidden");
    } catch {
      dom.cameraDeviceWrap.classList.add("hidden");
    }
  }

  async function toggleTorch() {
    if (!mediaStream) {
      return;
    }
    const track = mediaStream.getVideoTracks()[0];
    if (!track) {
      return;
    }
    const nextState = !torchEnabled;
    try {
      await track.applyConstraints({
        advanced: [{ torch: nextState }],
      });
      torchEnabled = nextState;
      updateTorchButtonUi();
    } catch (error) {
      ui.showAlert(
        dom.alert,
        (error && error.message) || "Unable to toggle flashlight on this camera."
      );
    }
  }

  function stopCamera() {
    if (scanIntervalId !== null) {
      window.clearInterval(scanIntervalId);
      scanIntervalId = null;
    }
    isTickRunning = false;
    torchEnabled = false;

    if (mediaStream) {
      mediaStream.getTracks().forEach((track) => track.stop());
      mediaStream = null;
    }

    if (dom.videoEl && dom.videoEl.srcObject) {
      const tracks = dom.videoEl.srcObject.getTracks();
      tracks.forEach((track) => track.stop());
      dom.videoEl.srcObject = null;
    }

    isScanningCamera = false;
    if (dom.cameraWrap) {
      dom.cameraWrap.classList.add("hidden");
    }
    if (dom.cameraFeedback) {
      dom.cameraFeedback.classList.add("hidden");
    }
    if (dom.cameraTorchBtn) {
      dom.cameraTorchBtn.classList.add("hidden");
      updateTorchButtonUi();
    }
    if (dom.cameraToggleBtn) {
      dom.cameraToggleBtn.textContent = "Start Camera";
      dom.cameraToggleBtn.classList.remove("is-active-camera");
    }
    if (dom.cameraStatus) {
      dom.cameraStatus.textContent = "Camera stopped. Ready for manual or camera scan.";
    }
  }

  async function startCamera(deviceIdOverride = null) {
    ui.hideAlert(dom.alert);

    if (!selectedDirection) {
      ui.showAlert(dom.alert, "Select ENTRY or EXIT first before starting the camera.");
      return;
    }

    if (
      !window.isSecureContext &&
      window.location.hostname !== "localhost" &&
      window.location.hostname !== "127.0.0.1"
    ) {
      ui.showAlert(
        dom.alert,
        "Camera scanning requires HTTPS or localhost (use Android USB adb reverse to http://localhost:5500)."
      );
      return;
    }

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      ui.showAlert(
        dom.alert,
        "Camera API is unavailable in this browser. Use the manual barcode fallback below."
      );
      return;
    }

    dom.cameraToggleBtn.disabled = true;
    dom.cameraStatus.textContent = "Initializing camera & barcode engines…";

    try {
      await initEngines();

      const videoConstraints = {
        width: { ideal: 1280 },
        height: { ideal: 720 },
      };
      if (deviceIdOverride) {
        videoConstraints.deviceId = { exact: deviceIdOverride };
      } else {
        videoConstraints.facingMode = { ideal: "environment" };
      }

      mediaStream = await navigator.mediaDevices.getUserMedia({
        video: videoConstraints,
        audio: false,
      });

      dom.videoEl.srcObject = mediaStream;
      await dom.videoEl.play();

      await configureTrackCapabilities(mediaStream);
      await populateCameraDeviceSelector(mediaStream);

      dom.cameraWrap.classList.remove("hidden");
      if (dom.cameraFeedback) {
        dom.cameraFeedback.textContent =
          "Scanning frame... hold barcode steady horizontally";
        dom.cameraFeedback.classList.remove("hidden");
      }

      isScanningCamera = true;
      tickCount = 0;
      dom.cameraToggleBtn.textContent = "Stop Camera";
      dom.cameraToggleBtn.classList.add("is-active-camera");

      const engineMode = nativeDetector
        ? "Native BarcodeDetector + ZXing Canvas"
        : "ZXing Dual-Orientation Canvas";
      dom.cameraStatus.textContent = `Camera active (${engineMode}) — hold barcode steady horizontally.`;

      scanIntervalId = window.setInterval(runScanTick, SCAN_INTERVAL_MS);
    } catch (error) {
      stopCamera();
      const msg =
        error && error.name === "NotAllowedError"
          ? "Camera permission denied. Allow browser camera access or use manual barcode input."
          : (error && error.message) ||
            "Unable to start camera scanner. Use manual barcode input below.";
      ui.showAlert(dom.alert, msg);
    } finally {
      dom.cameraToggleBtn.disabled = false;
    }
  }

  function bindEvents() {
    dom.dirEntryBtn.addEventListener("click", () => setDirection("ENTRY"));
    dom.dirExitBtn.addEventListener("click", () => setDirection("EXIT"));
    dom.refreshBtn.addEventListener("click", loadActiveSessions);
    dom.sessionSelect.addEventListener("change", loadOccupancy);

    dom.cameraToggleBtn.addEventListener("click", () => {
      if (isScanningCamera) {
        stopCamera();
      } else {
        startCamera();
      }
    });

    if (dom.cameraTorchBtn) {
      dom.cameraTorchBtn.addEventListener("click", toggleTorch);
    }

    if (dom.cameraDeviceSelect) {
      dom.cameraDeviceSelect.addEventListener("change", () => {
        const chosenId = dom.cameraDeviceSelect.value;
        if (chosenId && isScanningCamera) {
          stopCamera();
          startCamera(chosenId);
        }
      });
    }

    if (dom.copyDecodedBtn) {
      dom.copyDecodedBtn.addEventListener("click", async () => {
        if (!lastDecodedText) {
          return;
        }
        try {
          if (navigator.clipboard && navigator.clipboard.writeText) {
            await navigator.clipboard.writeText(lastDecodedText);
            dom.copyDecodedBtn.textContent = "Copied!";
            window.setTimeout(() => {
              dom.copyDecodedBtn.textContent = "Copy";
            }, 1200);
          }
        } catch {
          // Clipboard permission may be restricted; manual input is already filled.
        }
      });
    }

    if (dom.fillDecodedBtn) {
      dom.fillDecodedBtn.addEventListener("click", () => {
        if (!lastDecodedText || !dom.manualInput) {
          return;
        }
        dom.manualInput.value = lastDecodedText;
        dom.manualInput.focus();
      });
    }

    dom.manualForm.addEventListener("submit", (event) => {
      event.preventDefault();
      submitScan(dom.manualInput.value, "manual");
    });

    window.addEventListener("pagehide", stopCamera);
    window.addEventListener("beforeunload", stopCamera);
  }

  async function activate() {
    if (!initialized) {
      cacheDom();
      bindEvents();
      setDirection(selectedDirection || "ENTRY");
      initialized = true;
    }
    await loadActiveSessions();
  }

  function deactivate() {
    if (isScanningCamera) {
      stopCamera();
    }
  }

  window.SmartMessScanner = { activate, deactivate };
})();
