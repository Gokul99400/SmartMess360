(() => {
  const api = window.SmartMessAPI;
  const ui = window.SmartMessUI;

  let initialized = false;
  let editingSessionId = null;
  let sessionsCache = [];
  let hostelStudentsCache = [];
  let plansCache = [];
  let studentSearchTimer = null;

  const dom = {};

  function todayIso() {
    const now = new Date();
    const y = now.getFullYear();
    const m = String(now.getMonth() + 1).padStart(2, "0");
    const d = String(now.getDate()).padStart(2, "0");
    return `${y}-${m}-${d}`;
  }

  function cacheDom() {
    dom.sessionAlert = document.getElementById("meal-session-alert");
    dom.sessionFormTitle = document.getElementById("meal-session-form-title");
    dom.sessionForm = document.getElementById("meal-session-form");
    dom.sessionDate = document.getElementById("meal-date");
    dom.sessionType = document.getElementById("meal-type");
    dom.sessionStart = document.getElementById("meal-start-time");
    dom.sessionEnd = document.getElementById("meal-end-time");
    dom.sessionPrice = document.getElementById("meal-price");
    dom.sessionCapacity = document.getElementById("meal-capacity");
    dom.sessionOpen = document.getElementById("meal-is-open");
    dom.sessionSaveBtn = document.getElementById("save-meal-session-btn");
    dom.sessionCancelBtn = document.getElementById("cancel-meal-session-btn");
    dom.refreshSessionsBtn = document.getElementById("refresh-meals-btn");
    dom.sessionsTableBody = document.getElementById("meal-sessions-table-body");

    dom.planAlert = document.getElementById("entitlement-alert");
    dom.planForm = document.getElementById("entitlement-form");
    dom.studentSearch = document.getElementById("entitlement-student-search");
    dom.studentSelect = document.getElementById("entitlement-student-select");
    dom.planFrom = document.getElementById("entitlement-valid-from");
    dom.planTo = document.getElementById("entitlement-valid-to");
    dom.planBreakfast = document.getElementById("entitlement-breakfast");
    dom.planLunch = document.getElementById("entitlement-lunch");
    dom.planDinner = document.getElementById("entitlement-dinner");
    dom.planSaveBtn = document.getElementById("save-entitlement-btn");
    dom.refreshPlansBtn = document.getElementById("refresh-entitlements-btn");
    dom.plansTableBody = document.getElementById("entitlements-table-body");
  }

  function resetSessionForm() {
    editingSessionId = null;
    dom.sessionFormTitle.textContent = "Create Meal Session";
    dom.sessionForm.reset();
    dom.sessionDate.value = todayIso();
    dom.sessionDate.disabled = false;
    dom.sessionType.disabled = false;
    dom.sessionStart.value = "12:30";
    dom.sessionEnd.value = "14:30";
    dom.sessionPrice.value = "60.00";
    dom.sessionCapacity.value = "150";
    dom.sessionOpen.checked = true;
    dom.sessionSaveBtn.querySelector(".btn-label").textContent = "Save Session";
    dom.sessionCancelBtn.classList.add("hidden");
  }

  function startEditSession(session) {
    editingSessionId = session.id;
    dom.sessionFormTitle.textContent = `Edit Session · ${session.date} (${session.meal_type})`;
    dom.sessionDate.value = session.date;
    dom.sessionDate.disabled = true;
    dom.sessionType.value = session.meal_type;
    dom.sessionType.disabled = true;
    dom.sessionStart.value = String(session.start_time).slice(0, 5);
    dom.sessionEnd.value = String(session.end_time).slice(0, 5);
    dom.sessionPrice.value = session.day_scholar_price;
    dom.sessionCapacity.value = String(session.capacity);
    dom.sessionOpen.checked = Boolean(session.is_open);
    dom.sessionSaveBtn.querySelector(".btn-label").textContent = "Update Session";
    dom.sessionCancelBtn.classList.remove("hidden");
    dom.sessionForm.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  function renderSessionsTable(sessions) {
    if (!sessions.length) {
      dom.sessionsTableBody.innerHTML =
        '<tr><td colspan="7" class="meta-text">No meal sessions created yet.</td></tr>';
      return;
    }

    dom.sessionsTableBody.innerHTML = sessions
      .map((session) => {
        const start = String(session.start_time).slice(0, 5);
        const end = String(session.end_time).slice(0, 5);
        const statusBadge = session.is_open
          ? '<span class="badge badge-ok"><span class="dot"></span><span>OPEN</span></span>'
          : '<span class="badge badge-error"><span class="dot"></span><span>CLOSED</span></span>';
        const toggleLabel = session.is_open ? "Close Session" : "Open Session";

        return `
          <tr data-session-id="${ui.escapeHtml(session.id)}">
            <td>${ui.escapeHtml(session.date)}</td>
            <td><strong>${ui.escapeHtml(session.meal_type)}</strong></td>
            <td>${ui.escapeHtml(start)} – ${ui.escapeHtml(end)}</td>
            <td>₹${ui.escapeHtml(session.day_scholar_price)}</td>
            <td>${ui.escapeHtml(session.capacity)}</td>
            <td>${statusBadge}</td>
            <td class="actions-cell">
              <button type="button" class="btn-secondary btn-xs" data-action="edit">Edit</button>
              <button type="button" class="btn-ghost btn-xs" data-action="toggle-open">${toggleLabel}</button>
            </td>
          </tr>
        `;
      })
      .join("");
  }

  async function loadSessions() {
    try {
      sessionsCache = await api.apiFetch("/meals", { method: "GET", auth: true });
      renderSessionsTable(sessionsCache);
    } catch (error) {
      ui.showAlert(dom.sessionAlert, error.message || "Failed to load meal sessions.");
    }
  }

  async function handleSaveSession(event) {
    event.preventDefault();
    ui.hideAlert(dom.sessionAlert);

    const priceNum = Number.parseFloat(dom.sessionPrice.value);
    const capacityNum = Number.parseInt(dom.sessionCapacity.value, 10);

    if (
      !dom.sessionStart.value ||
      !dom.sessionEnd.value ||
      Number.isNaN(priceNum) ||
      priceNum <= 0 ||
      Number.isNaN(capacityNum) ||
      capacityNum <= 0
    ) {
      ui.showAlert(
        dom.sessionAlert,
        "Provide valid start/end times, positive price, and positive capacity."
      );
      return;
    }

    ui.setButtonLoading(dom.sessionSaveBtn, true);
    try {
      if (editingSessionId) {
        const updated = await api.apiFetch(`/meals/${editingSessionId}`, {
          method: "PATCH",
          auth: true,
          body: {
            start_time: dom.sessionStart.value,
            end_time: dom.sessionEnd.value,
            day_scholar_price: priceNum.toFixed(2),
            capacity: capacityNum,
            is_open: dom.sessionOpen.checked,
          },
        });
        ui.showAlert(
          dom.sessionAlert,
          `Updated ${updated.meal_type} session on ${updated.date}.`,
          "success"
        );
      } else {
        const created = await api.apiFetch("/meals", {
          method: "POST",
          auth: true,
          body: {
            date: dom.sessionDate.value,
            meal_type: dom.sessionType.value,
            start_time: dom.sessionStart.value,
            end_time: dom.sessionEnd.value,
            day_scholar_price: priceNum.toFixed(2),
            capacity: capacityNum,
            is_open: dom.sessionOpen.checked,
          },
        });
        ui.showAlert(
          dom.sessionAlert,
          `Created ${created.meal_type} session for ${created.date}.`,
          "success"
        );
      }
      resetSessionForm();
      await loadSessions();
    } catch (error) {
      ui.showAlert(dom.sessionAlert, error.message || "Could not save meal session.");
    } finally {
      ui.setButtonLoading(dom.sessionSaveBtn, false);
    }
  }

  async function handleSessionsTableClick(event) {
    const button = event.target.closest("button[data-action]");
    if (!button) {
      return;
    }
    const row = button.closest("tr[data-session-id]");
    if (!row) {
      return;
    }
    const session = sessionsCache.find((s) => s.id === row.dataset.sessionId);
    if (!session) {
      return;
    }

    if (button.dataset.action === "edit") {
      ui.hideAlert(dom.sessionAlert);
      startEditSession(session);
      return;
    }

    if (button.dataset.action === "toggle-open") {
      ui.hideAlert(dom.sessionAlert);
      button.disabled = true;
      try {
        const updated = await api.apiFetch(`/meals/${session.id}`, {
          method: "PATCH",
          auth: true,
          body: { is_open: !session.is_open },
        });
        ui.showAlert(
          dom.sessionAlert,
          `${updated.meal_type} (${updated.date}) is now ${updated.is_open ? "OPEN" : "CLOSED"}.`,
          "success"
        );
        await loadSessions();
      } catch (error) {
        ui.showAlert(dom.sessionAlert, error.message || "Failed to toggle session.");
      } finally {
        button.disabled = false;
      }
    }
  }

  async function loadHostelStudents(searchTerm = "") {
    const params = new URLSearchParams({
      category: "HOSTEL",
      is_active: "true",
      limit: "200",
      offset: "0",
    });
    if (searchTerm.trim()) {
      params.set("search", searchTerm.trim());
    }

    try {
      const result = await api.apiFetch(`/students?${params.toString()}`, {
        method: "GET",
        auth: true,
      });
      hostelStudentsCache = result.items || [];
      if (!hostelStudentsCache.length) {
        dom.studentSelect.innerHTML =
          '<option value="">No active HOSTEL students found</option>';
        return;
      }
      dom.studentSelect.innerHTML = hostelStudentsCache
        .map(
          (student) =>
            `<option value="${ui.escapeHtml(student.id)}">${ui.escapeHtml(
              student.roll_number
            )} · ${ui.escapeHtml(student.name)} (${ui.escapeHtml(
              student.department
            )})</option>`
        )
        .join("");
    } catch (error) {
      ui.showAlert(dom.planAlert, error.message || "Failed to load hostel students.");
    }
  }

  function renderPlansTable(plans) {
    if (!plans.length) {
      dom.plansTableBody.innerHTML =
        '<tr><td colspan="5" class="meta-text">No hostel meal plans assigned yet.</td></tr>';
      return;
    }

    dom.plansTableBody.innerHTML = plans
      .map((plan) => {
        const meals = [
          plan.breakfast ? "Breakfast" : null,
          plan.lunch ? "Lunch" : null,
          plan.dinner ? "Dinner" : null,
        ].filter(Boolean);
        const mealText = meals.length ? meals.join(", ") : "None";
        const statusBadge = plan.is_active
          ? '<span class="badge badge-ok"><span class="dot"></span><span>Active</span></span>'
          : '<span class="badge badge-error"><span class="dot"></span><span>Inactive</span></span>';
        const toggleLabel = plan.is_active ? "Deactivate" : "Activate";

        return `
          <tr data-plan-id="${ui.escapeHtml(plan.id)}">
            <td><code>${ui.escapeHtml(plan.student_roll_number)}</code> · ${ui.escapeHtml(
              plan.student_name
            )}</td>
            <td>${ui.escapeHtml(plan.valid_from)} → ${ui.escapeHtml(plan.valid_to)}</td>
            <td>${ui.escapeHtml(mealText)}</td>
            <td>${statusBadge}</td>
            <td class="actions-cell">
              <button type="button" class="btn-ghost btn-xs" data-action="toggle-plan">${toggleLabel}</button>
            </td>
          </tr>
        `;
      })
      .join("");
  }

  async function loadPlans() {
    try {
      plansCache = await api.apiFetch("/entitlements", {
        method: "GET",
        auth: true,
      });
      renderPlansTable(plansCache);
    } catch (error) {
      ui.showAlert(dom.planAlert, error.message || "Failed to load meal plans.");
    }
  }

  async function handleSavePlan(event) {
    event.preventDefault();
    ui.hideAlert(dom.planAlert);

    const studentId = dom.studentSelect.value;
    if (!studentId) {
      ui.showAlert(dom.planAlert, "Select an active HOSTEL student first.");
      return;
    }
    if (!dom.planFrom.value || !dom.planTo.value) {
      ui.showAlert(dom.planAlert, "Select both Valid From and Valid To dates.");
      return;
    }

    ui.setButtonLoading(dom.planSaveBtn, true);
    try {
      const created = await api.apiFetch("/entitlements", {
        method: "POST",
        auth: true,
        body: {
          student_id: studentId,
          valid_from: dom.planFrom.value,
          valid_to: dom.planTo.value,
          breakfast: dom.planBreakfast.checked,
          lunch: dom.planLunch.checked,
          dinner: dom.planDinner.checked,
          is_active: true,
        },
      });
      ui.showAlert(
        dom.planAlert,
        `Assigned meal plan to ${created.student_roll_number} (${created.valid_from} to ${created.valid_to}).`,
        "success"
      );
      await loadPlans();
    } catch (error) {
      ui.showAlert(dom.planAlert, error.message || "Could not assign meal plan.");
    } finally {
      ui.setButtonLoading(dom.planSaveBtn, false);
    }
  }

  async function handlePlansTableClick(event) {
    const button = event.target.closest('button[data-action="toggle-plan"]');
    if (!button) {
      return;
    }
    const row = button.closest("tr[data-plan-id]");
    if (!row) {
      return;
    }
    const plan = plansCache.find((p) => p.id === row.dataset.planId);
    if (!plan) {
      return;
    }

    ui.hideAlert(dom.planAlert);
    button.disabled = true;
    try {
      const updated = await api.apiFetch(`/entitlements/${plan.id}`, {
        method: "PATCH",
        auth: true,
        body: { is_active: !plan.is_active },
      });
      ui.showAlert(
        dom.planAlert,
        `Plan for ${updated.student_roll_number} is now ${
          updated.is_active ? "Active" : "Inactive"
        }.`,
        "success"
      );
      await loadPlans();
    } catch (error) {
      ui.showAlert(dom.planAlert, error.message || "Failed to update meal plan.");
    } finally {
      button.disabled = false;
    }
  }

  function bindEvents() {
    dom.sessionForm.addEventListener("submit", handleSaveSession);
    dom.sessionCancelBtn.addEventListener("click", () => {
      ui.hideAlert(dom.sessionAlert);
      resetSessionForm();
    });
    dom.refreshSessionsBtn.addEventListener("click", loadSessions);
    dom.sessionsTableBody.addEventListener("click", handleSessionsTableClick);

    dom.planForm.addEventListener("submit", handleSavePlan);
    dom.refreshPlansBtn.addEventListener("click", loadPlans);
    dom.plansTableBody.addEventListener("click", handlePlansTableClick);
    dom.studentSearch.addEventListener("input", () => {
      window.clearTimeout(studentSearchTimer);
      studentSearchTimer = window.setTimeout(
        () => loadHostelStudents(dom.studentSearch.value),
        250
      );
    });
  }

  async function activate() {
    if (!initialized) {
      cacheDom();
      resetSessionForm();
      const today = todayIso();
      dom.planFrom.value = today;
      dom.planTo.value = today;
      bindEvents();
      initialized = true;
    }
    await Promise.all([
      loadSessions(),
      loadHostelStudents(dom.studentSearch.value),
      loadPlans(),
    ]);
  }

  async function loadStaffActivePreview(containerEl) {
    if (!containerEl) {
      return;
    }
    containerEl.innerHTML = '<p class="meta-text">Loading open meal sessions…</p>';
    try {
      const active = await api.apiFetch("/meals/active", {
        method: "GET",
        auth: true,
      });
      if (!active.length) {
        containerEl.innerHTML =
          '<p class="meta-text">No meal sessions are currently open.</p>';
        return;
      }
      containerEl.innerHTML = `
        <div class="preview-list">
          ${active
            .map(
              (s) => `
              <div class="preview-pill">
                <strong>${ui.escapeHtml(s.meal_type)}</strong>
                <span>${ui.escapeHtml(s.date)} · ${ui.escapeHtml(
                String(s.start_time).slice(0, 5)
              )}–${ui.escapeHtml(String(s.end_time).slice(0, 5))}</span>
                <span class="badge badge-ok"><span class="dot"></span><span>OPEN</span></span>
              </div>
            `
            )
            .join("")}
        </div>
      `;
    } catch (error) {
      containerEl.innerHTML = `<p class="meta-text">${ui.escapeHtml(
        error.message || "Unable to fetch open sessions."
      )}</p>`;
    }
  }

  window.SmartMessMeals = { activate, loadStaffActivePreview };
})();
