(() => {
  const api = window.SmartMessAPI;
  const ui = window.SmartMessUI;

  let initialized = false;
  let activeSessions = [];
  let activeOrder = null;
  let searchTimer = null;

  const dom = {};

  function cacheDom() {
    dom.alert = document.getElementById("billing-alert");
    dom.refreshBtn = document.getElementById("billing-refresh-btn");

    dom.orderForm = document.getElementById("create-order-form");
    dom.studentSearch = document.getElementById("billing-student-search");
    dom.studentSelect = document.getElementById("billing-student-select");
    dom.sessionSelect = document.getElementById("billing-session-select");
    dom.priceDisplay = document.getElementById("billing-price-display");
    dom.generateBtn = document.getElementById("generate-order-btn");

    dom.activeOrderCard = document.getElementById("active-order-card");
    dom.activeOrderId = document.getElementById("active-order-id");
    dom.activeOrderStudent = document.getElementById("active-order-student");
    dom.activeOrderMeal = document.getElementById("active-order-meal");
    dom.activeOrderAmount = document.getElementById("active-order-amount");
    dom.activeOrderBadge = document.getElementById("active-order-badge");
    dom.sandboxActions = document.getElementById("sandbox-actions");
    dom.simPaidBtn = document.getElementById("sim-paid-btn");
    dom.simFailedBtn = document.getElementById("sim-failed-btn");

    dom.statusFilter = document.getElementById("billing-status-filter");
    dom.paymentsBody = document.getElementById("payments-table-body");

    dom.receiptCard = document.getElementById("receipt-card");
    dom.closeReceiptBtn = document.getElementById("close-receipt-btn");
    dom.receiptNumber = document.getElementById("receipt-number");
    dom.receiptStudent = document.getElementById("receipt-student");
    dom.receiptMeal = document.getElementById("receipt-meal");
    dom.receiptAmount = document.getElementById("receipt-amount");
    dom.receiptStatus = document.getElementById("receipt-status");
    dom.receiptRef = document.getElementById("receipt-ref");
    dom.receiptTime = document.getElementById("receipt-time");
  }

  function statusBadgeHtml(status) {
    const cls =
      status === "PAID"
        ? "badge-ok"
        : status === "PENDING"
        ? "badge-checking"
        : "badge-error";
    return `<span class="badge ${cls}"><span class="dot"></span><span>${ui.escapeHtml(
      status
    )}</span></span>`;
  }

  function updateSelectedSessionPrice() {
    const selectedId = dom.sessionSelect.value;
    const session = activeSessions.find((item) => item.id === selectedId);
    dom.priceDisplay.textContent = session
      ? `₹${session.day_scholar_price}`
      : "—";
  }

  async function loadDayScholars(search = "") {
    const query = search.trim()
      ? `?search=${encodeURIComponent(search.trim())}`
      : "";
    try {
      const students = await api.apiFetch(`/payments/day-scholars${query}`, {
        method: "GET",
        auth: true,
      });
      if (!students.length) {
        dom.studentSelect.innerHTML =
          '<option value="">No active DAY_SCHOLAR students found</option>';
        return;
      }
      dom.studentSelect.innerHTML = students
        .map(
          (stu) =>
            `<option value="${ui.escapeHtml(stu.id)}">${ui.escapeHtml(
              stu.roll_number
            )} · ${ui.escapeHtml(stu.name)} (${ui.escapeHtml(
              stu.department
            )})</option>`
        )
        .join("");
    } catch (error) {
      ui.showAlert(dom.alert, error.message || "Failed to load day scholars.");
    }
  }

  async function loadActiveSessions() {
    const previous = dom.sessionSelect.value;
    try {
      activeSessions = await api.apiFetch("/meals/active", {
        method: "GET",
        auth: true,
      });
      if (!activeSessions.length) {
        dom.sessionSelect.innerHTML =
          '<option value="">No open meal sessions available</option>';
        updateSelectedSessionPrice();
        return;
      }
      dom.sessionSelect.innerHTML = activeSessions
        .map(
          (s) =>
            `<option value="${ui.escapeHtml(s.id)}">${ui.escapeHtml(
              s.meal_type
            )} · ${ui.escapeHtml(s.date)} (₹${ui.escapeHtml(
              s.day_scholar_price
            )})</option>`
        )
        .join("");
      if (previous && activeSessions.some((s) => s.id === previous)) {
        dom.sessionSelect.value = previous;
      }
      updateSelectedSessionPrice();
    } catch (error) {
      ui.showAlert(dom.alert, error.message || "Failed to load open sessions.");
    }
  }

  function renderActiveOrderCard(order) {
    if (!order) {
      dom.activeOrderCard.classList.add("hidden");
      return;
    }
    dom.activeOrderCard.classList.remove("hidden");
    dom.activeOrderId.textContent = order.order_id;
    dom.activeOrderStudent.textContent = `${order.student_roll_number} · ${order.student_name}`;
    dom.activeOrderMeal.textContent = `${order.meal_type} (${order.meal_date})`;
    dom.activeOrderAmount.textContent = `₹${order.amount} ${order.currency}`;
    dom.activeOrderBadge.innerHTML = statusBadgeHtml(order.status);

    const showSandbox =
      order.provider === "mock" && order.status === "PENDING";
    dom.sandboxActions.classList.toggle("hidden", !showSandbox);
  }

  async function loadPayments() {
    const statusFilter = dom.statusFilter.value;
    const query =
      statusFilter !== "ALL"
        ? `?status=${encodeURIComponent(statusFilter)}`
        : "";
    try {
      const payments = await api.apiFetch(`/payments${query}`, {
        method: "GET",
        auth: true,
      });
      if (!payments.length) {
        dom.paymentsBody.innerHTML =
          '<tr><td colspan="7" class="meta-text">No payment records match the selected filter.</td></tr>';
        return;
      }
      dom.paymentsBody.innerHTML = payments
        .map((p) => {
          const timeText = new Date(p.created_at).toLocaleString();
          return `
            <tr data-payment-id="${ui.escapeHtml(p.id)}">
              <td><code>${ui.escapeHtml(p.provider_reference || "-")}</code></td>
              <td><code>${ui.escapeHtml(p.student_roll_number)}</code> · ${ui.escapeHtml(
                p.student_name
              )}</td>
              <td>${ui.escapeHtml(p.meal_type)} (${ui.escapeHtml(
                p.meal_date
              )})</td>
              <td>₹${ui.escapeHtml(p.amount)}</td>
              <td>${statusBadgeHtml(p.status)}</td>
              <td>${ui.escapeHtml(timeText)}</td>
              <td>
                <button type="button" class="btn-secondary btn-xs" data-action="view-receipt">
                  View Receipt
                </button>
              </td>
            </tr>
          `;
        })
        .join("");
    } catch (error) {
      ui.showAlert(dom.alert, error.message || "Failed to load payments ledger.");
    }
  }

  async function handleGenerateOrder(event) {
    event.preventDefault();
    ui.hideAlert(dom.alert);

    const studentId = dom.studentSelect.value;
    const sessionId = dom.sessionSelect.value;
    if (!studentId || !sessionId) {
      ui.showAlert(
        dom.alert,
        "Select both an active DAY_SCHOLAR student and an open meal session."
      );
      return;
    }

    ui.setButtonLoading(dom.generateBtn, true);
    try {
      activeOrder = await api.apiFetch("/payments/orders", {
        method: "POST",
        auth: true,
        body: {
          student_id: studentId,
          meal_session_id: sessionId,
        },
      });
      renderActiveOrderCard(activeOrder);
      ui.showAlert(
        dom.alert,
        `Generated PENDING order ${activeOrder.order_id} for ₹${activeOrder.amount}.`,
        "success"
      );
      await loadPayments();
    } catch (error) {
      ui.showAlert(dom.alert, error.message || "Could not create payment order.");
    } finally {
      ui.setButtonLoading(dom.generateBtn, false);
    }
  }

  async function handleSimulate(eventStatus) {
    if (!activeOrder) {
      return;
    }
    ui.hideAlert(dom.alert);
    dom.simPaidBtn.disabled = true;
    dom.simFailedBtn.disabled = true;

    try {
      const outcome = await api.apiFetch("/payments/sandbox/simulate", {
        method: "POST",
        auth: true,
        body: {
          order_id: activeOrder.order_id,
          event_status: eventStatus,
        },
      });
      activeOrder.status =
        outcome.status === "ALREADY_PAID" ? "PAID" : outcome.status;
      renderActiveOrderCard(activeOrder);
      ui.showAlert(
        dom.alert,
        outcome.message || `Webhook processed (${outcome.status}).`,
        activeOrder.status === "PAID" ? "success" : "error"
      );
      await loadPayments();
    } catch (error) {
      ui.showAlert(dom.alert, error.message || "Webhook simulation failed.");
    } finally {
      dom.simPaidBtn.disabled = false;
      dom.simFailedBtn.disabled = false;
    }
  }

  async function handleLedgerClick(event) {
    const button = event.target.closest('button[data-action="view-receipt"]');
    if (!button) {
      return;
    }
    const row = button.closest("tr[data-payment-id]");
    if (!row) {
      return;
    }

    ui.hideAlert(dom.alert);
    try {
      const receipt = await api.apiFetch(
        `/payments/${encodeURIComponent(row.dataset.paymentId)}/receipt`,
        { method: "GET", auth: true }
      );
      dom.receiptNumber.textContent = receipt.receipt_number;
      dom.receiptStudent.textContent = `${receipt.student_roll_number} · ${receipt.student_name}`;
      dom.receiptMeal.textContent = `${receipt.meal_type} (${receipt.meal_date})`;
      dom.receiptAmount.textContent = `₹${receipt.amount} ${receipt.currency}`;
      dom.receiptStatus.innerHTML = statusBadgeHtml(receipt.status);
      dom.receiptRef.textContent = receipt.provider_reference || "—";
      dom.receiptTime.textContent = new Date(
        receipt.created_at
      ).toLocaleString();
      dom.receiptCard.classList.remove("hidden");
      dom.receiptCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
    } catch (error) {
      ui.showAlert(dom.alert, error.message || "Failed to load receipt.");
    }
  }

  function bindEvents() {
    dom.refreshBtn.addEventListener("click", activate);
    dom.sessionSelect.addEventListener("change", updateSelectedSessionPrice);
    dom.studentSearch.addEventListener("input", () => {
      window.clearTimeout(searchTimer);
      searchTimer = window.setTimeout(
        () => loadDayScholars(dom.studentSearch.value),
        250
      );
    });
    dom.orderForm.addEventListener("submit", handleGenerateOrder);
    dom.simPaidBtn.addEventListener("click", () => handleSimulate("PAID"));
    dom.simFailedBtn.addEventListener("click", () => handleSimulate("FAILED"));
    dom.statusFilter.addEventListener("change", loadPayments);
    dom.paymentsBody.addEventListener("click", handleLedgerClick);
    dom.closeReceiptBtn.addEventListener("click", () => {
      dom.receiptCard.classList.add("hidden");
    });
  }

  async function activate() {
    if (!initialized) {
      cacheDom();
      bindEvents();
      initialized = true;
    }
    await Promise.all([
      loadDayScholars(dom.studentSearch.value),
      loadActiveSessions(),
      loadPayments(),
    ]);
  }

  window.SmartMessBilling = { activate };
})();
