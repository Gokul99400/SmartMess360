(() => {
  const api = window.SmartMessAPI;
  const ui = window.SmartMessUI;

  let initialized = false;
  let editingStudentId = null;
  let currentStudents = [];
  let searchTimer = null;

  const dom = {};

  function cacheDom() {
    dom.alert = document.getElementById("student-alert");
    dom.searchInput = document.getElementById("student-search");
    dom.categoryFilter = document.getElementById("student-category-filter");
    dom.activeFilter = document.getElementById("student-active-filter");
    dom.refreshBtn = document.getElementById("refresh-students-btn");
    dom.addBtn = document.getElementById("open-add-student-btn");
    dom.totalCount = document.getElementById("student-total-count");
    dom.tableBody = document.getElementById("students-table-body");

    dom.formCard = document.getElementById("student-form-card");
    dom.formTitle = document.getElementById("student-form-title");
    dom.form = document.getElementById("student-form");
    dom.rollInput = document.getElementById("student-roll");
    dom.nameInput = document.getElementById("student-name");
    dom.deptInput = document.getElementById("student-dept");
    dom.yearInput = document.getElementById("student-year");
    dom.categoryInput = document.getElementById("student-category");
    dom.barcodeInput = document.getElementById("student-barcode");
    dom.barcodeHint = document.getElementById("student-barcode-hint");
    dom.saveBtn = document.getElementById("save-student-btn");
    dom.cancelBtn = document.getElementById("cancel-student-btn");

    dom.downloadSampleBtn = document.getElementById("download-sample-csv-btn");
    dom.csvForm = document.getElementById("csv-import-form");
    dom.csvFileInput = document.getElementById("csv-file-input");
    dom.csvImportBtn = document.getElementById("csv-import-btn");
    dom.csvSummary = document.getElementById("csv-import-summary");
    dom.csvErrorsWrap = document.getElementById("csv-errors-wrap");
    dom.csvErrorsBody = document.getElementById("csv-errors-body");
  }

  function openCreateForm() {
    editingStudentId = null;
    dom.formTitle.textContent = "Add Student";
    dom.form.reset();
    dom.rollInput.disabled = false;
    dom.yearInput.value = "1";
    dom.categoryInput.value = "HOSTEL";
    dom.barcodeHint.textContent =
      "Optional. Trims spaces only and preserves leading zeros.";
    dom.saveBtn.querySelector(".btn-label").textContent = "Save Student";
    dom.formCard.classList.remove("hidden");
    dom.rollInput.focus();
  }

  function openEditForm(student) {
    editingStudentId = student.id;
    dom.formTitle.textContent = `Edit Student · ${student.roll_number}`;
    dom.rollInput.value = student.roll_number;
    dom.rollInput.disabled = true;
    dom.nameInput.value = student.name;
    dom.deptInput.value = student.department;
    dom.yearInput.value = String(student.year);
    dom.categoryInput.value = student.category;
    dom.barcodeInput.value = "";
    dom.barcodeHint.textContent = student.has_barcode
      ? "Barcode already registered. Enter a new barcode only to replace it."
      : "No barcode registered yet. Enter a barcode to bind one.";
    dom.saveBtn.querySelector(".btn-label").textContent = "Update Student";
    dom.formCard.classList.remove("hidden");
    dom.formCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  function closeForm() {
    editingStudentId = null;
    dom.form.reset();
    dom.rollInput.disabled = false;
    dom.formCard.classList.add("hidden");
  }

  function buildListQuery() {
    const params = new URLSearchParams();
    const search = dom.searchInput.value.trim();
    const category = dom.categoryFilter.value;
    const active = dom.activeFilter.value;

    if (search) {
      params.set("search", search);
    }
    if (category !== "ALL") {
      params.set("category", category);
    }
    if (active !== "ALL") {
      params.set("is_active", active);
    }
    params.set("limit", "100");
    params.set("offset", "0");
    return `/students?${params.toString()}`;
  }

  function renderStudentsTable(items, total) {
    dom.totalCount.textContent = `${total} student${total === 1 ? "" : "s"}`;

    if (!items.length) {
      dom.tableBody.innerHTML =
        '<tr><td colspan="8" class="meta-text">No students match the current filters.</td></tr>';
      return;
    }

    dom.tableBody.innerHTML = items
      .map((student) => {
        const categoryBadge =
          student.category === "HOSTEL"
            ? '<span class="badge badge-ok"><span class="dot"></span><span>HOSTEL</span></span>'
            : '<span class="badge badge-checking"><span class="dot"></span><span>DAY_SCHOLAR</span></span>';
        const barcodeBadge = student.has_barcode
          ? '<span class="badge badge-ok"><span class="dot"></span><span>Registered</span></span>'
          : '<span class="badge badge-error"><span class="dot"></span><span>Missing</span></span>';
        const statusBadge = student.is_active
          ? '<span class="badge badge-ok"><span class="dot"></span><span>Active</span></span>'
          : '<span class="badge badge-error"><span class="dot"></span><span>Inactive</span></span>';
        const toggleLabel = student.is_active ? "Deactivate" : "Reactivate";

        return `
          <tr data-student-id="${ui.escapeHtml(student.id)}">
            <td><code>${ui.escapeHtml(student.roll_number)}</code></td>
            <td>${ui.escapeHtml(student.name)}</td>
            <td>${ui.escapeHtml(student.department)}</td>
            <td>${ui.escapeHtml(student.year)}</td>
            <td>${categoryBadge}</td>
            <td>${barcodeBadge}</td>
            <td>${statusBadge}</td>
            <td class="actions-cell">
              <button type="button" class="btn-secondary btn-xs" data-action="edit">Edit</button>
              <button type="button" class="btn-ghost btn-xs" data-action="toggle-active">${toggleLabel}</button>
            </td>
          </tr>
        `;
      })
      .join("");
  }

  async function loadStudents() {
    try {
      const result = await api.apiFetch(buildListQuery(), {
        method: "GET",
        auth: true,
      });
      currentStudents = result.items || [];
      renderStudentsTable(currentStudents, result.total || 0);
    } catch (error) {
      ui.showAlert(dom.alert, error.message || "Failed to load students.");
    }
  }

  async function handleSaveStudent(event) {
    event.preventDefault();
    ui.hideAlert(dom.alert);

    const payload = {
      name: dom.nameInput.value.trim(),
      department: dom.deptInput.value.trim(),
      year: Number.parseInt(dom.yearInput.value, 10),
      category: dom.categoryInput.value,
    };

    const barcodeRaw = dom.barcodeInput.value.trim();
    if (barcodeRaw) {
      payload.barcode = barcodeRaw;
    }

    if (!editingStudentId) {
      payload.roll_number = dom.rollInput.value.trim();
      if (!payload.roll_number) {
        ui.showAlert(dom.alert, "Roll number is required.");
        return;
      }
    }

    if (!payload.name || !payload.department || Number.isNaN(payload.year)) {
      ui.showAlert(dom.alert, "Name, department, and valid year (1-6) are required.");
      return;
    }

    ui.setButtonLoading(dom.saveBtn, true);
    try {
      if (editingStudentId) {
        const updated = await api.apiFetch(`/students/${editingStudentId}`, {
          method: "PATCH",
          auth: true,
          body: payload,
        });
        ui.showAlert(
          dom.alert,
          `Updated student '${updated.roll_number}'.`,
          "success"
        );
      } else {
        const created = await api.apiFetch("/students", {
          method: "POST",
          auth: true,
          body: payload,
        });
        ui.showAlert(
          dom.alert,
          `Created student '${created.roll_number}'.`,
          "success"
        );
      }
      closeForm();
      await loadStudents();
    } catch (error) {
      ui.showAlert(dom.alert, error.message || "Could not save student.");
    } finally {
      ui.setButtonLoading(dom.saveBtn, false);
    }
  }

  async function handleTableClick(event) {
    const button = event.target.closest("button[data-action]");
    if (!button) {
      return;
    }
    const row = button.closest("tr[data-student-id]");
    if (!row) {
      return;
    }
    const student = currentStudents.find((s) => s.id === row.dataset.studentId);
    if (!student) {
      return;
    }

    const action = button.dataset.action;
    if (action === "edit") {
      ui.hideAlert(dom.alert);
      openEditForm(student);
      return;
    }

    if (action === "toggle-active") {
      ui.hideAlert(dom.alert);
      button.disabled = true;
      try {
        const updated = await api.apiFetch(`/students/${student.id}`, {
          method: "PATCH",
          auth: true,
          body: { is_active: !student.is_active },
        });
        ui.showAlert(
          dom.alert,
          `${updated.is_active ? "Reactivated" : "Deactivated"} student '${updated.roll_number}'.`,
          "success"
        );
        await loadStudents();
      } catch (error) {
        ui.showAlert(dom.alert, error.message || "Failed to update student status.");
      } finally {
        button.disabled = false;
      }
    }
  }

  async function handleDownloadSampleCsv() {
    ui.hideAlert(dom.alert);
    try {
      const response = await fetch(`${api.API_BASE_URL}/students/sample-csv`, {
        method: "GET",
        headers: { Authorization: `Bearer ${api.getToken()}` },
      });
      if (!response.ok) {
        throw new Error(`Failed to download sample CSV (HTTP ${response.status})`);
      }
      const blob = await response.blob();
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "students_sample.csv";
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
    } catch (error) {
      ui.showAlert(dom.alert, error.message || "Unable to download sample CSV.");
    }
  }

  async function handleCsvImport(event) {
    event.preventDefault();
    ui.hideAlert(dom.alert);
    ui.hideAlert(dom.csvSummary);
    dom.csvErrorsWrap.classList.add("hidden");
    dom.csvErrorsBody.innerHTML = "";

    const file = dom.csvFileInput.files[0];
    if (!file) {
      ui.showAlert(dom.csvSummary, "Please choose a CSV file to import.");
      return;
    }

    const formData = new FormData();
    formData.append("file", file);

    ui.setButtonLoading(dom.csvImportBtn, true);
    try {
      const result = await api.apiFetch("/students/import", {
        method: "POST",
        auth: true,
        body: formData,
      });

      const summaryKind = result.failed_count > 0 ? "error" : "success";
      ui.showAlert(
        dom.csvSummary,
        `Import finished: ${result.imported_count} imported, ${result.failed_count} failed.`,
        result.imported_count > 0 && result.failed_count === 0 ? "success" : summaryKind
      );

      if (result.errors && result.errors.length > 0) {
        dom.csvErrorsBody.innerHTML = result.errors
          .map(
            (err) => `
              <tr>
                <td>${ui.escapeHtml(err.row)}</td>
                <td><code>${ui.escapeHtml(err.roll_number)}</code></td>
                <td>${ui.escapeHtml(err.reason)}</td>
              </tr>
            `
          )
          .join("");
        dom.csvErrorsWrap.classList.remove("hidden");
      }

      dom.csvForm.reset();
      await loadStudents();
    } catch (error) {
      ui.showAlert(dom.csvSummary, error.message || "CSV import failed.");
    } finally {
      ui.setButtonLoading(dom.csvImportBtn, false);
    }
  }

  function bindEvents() {
    dom.addBtn.addEventListener("click", openCreateForm);
    dom.cancelBtn.addEventListener("click", closeForm);
    dom.refreshBtn.addEventListener("click", loadStudents);
    dom.form.addEventListener("submit", handleSaveStudent);
    dom.tableBody.addEventListener("click", handleTableClick);
    dom.downloadSampleBtn.addEventListener("click", handleDownloadSampleCsv);
    dom.csvForm.addEventListener("submit", handleCsvImport);

    dom.categoryFilter.addEventListener("change", loadStudents);
    dom.activeFilter.addEventListener("change", loadStudents);
    dom.searchInput.addEventListener("input", () => {
      window.clearTimeout(searchTimer);
      searchTimer = window.setTimeout(loadStudents, 250);
    });
  }

  async function activate() {
    if (!initialized) {
      cacheDom();
      bindEvents();
      initialized = true;
    }
    await loadStudents();
  }

  window.SmartMessStudents = { activate };
})();
