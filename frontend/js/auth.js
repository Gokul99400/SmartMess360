(() => {
  const api = window.SmartMessAPI;
  const ui = window.SmartMessUI;

  const ROLE_TABS = {
    ADMIN: [
      { id: "staff-mgmt", label: "Staff Management", type: "staff" },
      { id: "students", label: "Students", type: "students" },
      { id: "meals", label: "Meals & Sessions", type: "meals" },
      { id: "scanner", label: "Scanner", type: "scanner" },
      { id: "billing", label: "Billing & Payments", type: "billing" },
      {
        id: "reports",
        label: "Reports & Audit",
        type: "placeholder",
        stage: "Stage 7+ · Planned",
        title: "Analytics, Food Waste & Audit Reports",
        desc: "Food waste tracking, attendance analytics, and audit exports will be available in upcoming stages.",
      },
    ],
    STAFF: [
      { id: "scanner", label: "Scanner", type: "scanner" },
      { id: "billing", label: "Billing & Payments", type: "billing" },
      {
        id: "queue",
        label: "Queue",
        type: "placeholder",
        stage: "Stage 7+ · Planned",
        title: "Dining Queue Management",
        desc: "Live token calling and capacity queue management will be enabled in upcoming stages.",
      },
    ],
    STUDENT: [
      {
        id: "student-portal",
        label: "Student Portal",
        type: "placeholder",
        stage: "Stage 3+ · Planned",
        title: "Student Meal Pass & History",
        desc: "Meal plan status, day-scholar payments, and visit history will appear here in upcoming stages.",
      },
    ],
  };

  const { showAlert, hideAlert, setButtonLoading, escapeHtml } = ui;

  async function initLoginPage() {
    if (api.getToken()) {
      try {
        await api.apiFetch("/auth/me", { method: "GET", auth: true });
        window.location.replace("./dashboard.html");
        return;
      } catch {
        api.clearAuthSession();
      }
    }

    const form = document.getElementById("login-form");
    const submitBtn = document.getElementById("login-submit");
    const alertEl = document.getElementById("login-alert");

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      hideAlert(alertEl);

      const username = form.username.value.trim();
      const password = form.password.value;

      if (!username || !password) {
        showAlert(alertEl, "Please enter both username and password.");
        return;
      }

      setButtonLoading(submitBtn, true);
      try {
        const result = await api.apiFetch("/auth/login", {
          method: "POST",
          body: { username, password },
        });
        api.setAuthSession(result.access_token, result.user);
        window.location.href = "./dashboard.html";
      } catch (error) {
        showAlert(alertEl, error.message || "Unable to sign in.");
      } finally {
        setButtonLoading(submitBtn, false);
      }
    });
  }

  function renderTabs(role, onSelect) {
    const tabsEl = document.getElementById("role-tabs");
    const tabs = ROLE_TABS[role] || ROLE_TABS.STUDENT;
    tabsEl.innerHTML = "";

    tabs.forEach((tab, index) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = `tab-btn${index === 0 ? " is-active" : ""}`;
      button.textContent = tab.label;
      button.dataset.tabId = tab.id;
      button.addEventListener("click", () => {
        tabsEl.querySelectorAll(".tab-btn").forEach((b) => {
          b.classList.toggle("is-active", b === button);
        });
        onSelect(tab);
      });
      tabsEl.appendChild(button);
    });

    if (tabs.length > 0) {
      onSelect(tabs[0]);
    }
  }

  async function loadStaffTable() {
    const tbody = document.getElementById("staff-table-body");
    const staffAlert = document.getElementById("staff-alert");
    try {
      const users = await api.apiFetch("/users", { method: "GET", auth: true });
      if (!users.length) {
        tbody.innerHTML =
          '<tr><td colspan="5" class="meta-text">No staff or admin accounts found.</td></tr>';
        return;
      }
      tbody.innerHTML = users
        .map((user) => {
          const created = new Date(user.created_at).toLocaleDateString();
          const roleClass =
            user.role === "ADMIN" ? "badge-ok" : "badge-checking";
          const statusLabel = user.is_active ? "Active" : "Disabled";
          return `
            <tr>
              <td><code>${escapeHtml(user.username)}</code></td>
              <td>${escapeHtml(user.full_name)}</td>
              <td><span class="badge ${roleClass}"><span class="dot"></span><span>${escapeHtml(user.role)}</span></span></td>
              <td>${escapeHtml(statusLabel)}</td>
              <td>${escapeHtml(created)}</td>
            </tr>
          `;
        })
        .join("");
    } catch (error) {
      showAlert(staffAlert, error.message || "Failed to load staff list.");
    }
  }

  async function initDashboardPage() {
    const token = api.getToken();
    if (!token) {
      window.location.replace("./login.html");
      return;
    }

    let currentUser;
    try {
      currentUser = await api.apiFetch("/auth/me", { method: "GET", auth: true });
    } catch {
      api.clearAuthSession();
      window.location.replace("./login.html");
      return;
    }

    document.getElementById("dashboard-loading").classList.add("hidden");
    document.getElementById("dashboard-content").classList.remove("hidden");

    document.getElementById("welcome-name").textContent = currentUser.full_name;
    document.getElementById(
      "welcome-meta"
    ).textContent = `Signed in as @${currentUser.username}`;
    document.getElementById("user-role-text").textContent = currentUser.role;

    const logoutBtn = document.getElementById("logout-btn");
    logoutBtn.addEventListener("click", () => {
      api.clearAuthSession();
      window.location.href = "./login.html";
    });

    const staffPanel = document.getElementById("panel-staff-mgmt");
    const studentsPanel = document.getElementById("panel-students");
    const mealsPanel = document.getElementById("panel-meals");
    const scannerPanel = document.getElementById("panel-scanner");
    const billingPanel = document.getElementById("panel-billing");
    const placeholderPanel = document.getElementById("panel-placeholder");
    const staffPreviewEl = document.getElementById("staff-active-sessions-preview");

    function handleTabChange(tab) {
      staffPanel.classList.add("hidden");
      if (studentsPanel) {
        studentsPanel.classList.add("hidden");
      }
      if (mealsPanel) {
        mealsPanel.classList.add("hidden");
      }
      if (scannerPanel) {
        scannerPanel.classList.add("hidden");
      }
      if (billingPanel) {
        billingPanel.classList.add("hidden");
      }
      if (tab.type !== "scanner" && window.SmartMessScanner) {
        window.SmartMessScanner.deactivate();
      }
      placeholderPanel.classList.add("hidden");
      if (staffPreviewEl) {
        staffPreviewEl.classList.add("hidden");
      }

      if (tab.type === "staff") {
        staffPanel.classList.remove("hidden");
      } else if (tab.type === "students" && studentsPanel) {
        studentsPanel.classList.remove("hidden");
        if (window.SmartMessStudents) {
          window.SmartMessStudents.activate();
        }
      } else if (tab.type === "meals" && mealsPanel) {
        mealsPanel.classList.remove("hidden");
        if (window.SmartMessMeals) {
          window.SmartMessMeals.activate();
        }
      } else if (tab.type === "scanner" && scannerPanel) {
        scannerPanel.classList.remove("hidden");
        if (window.SmartMessScanner) {
          window.SmartMessScanner.activate();
        }
      } else if (tab.type === "billing" && billingPanel) {
        billingPanel.classList.remove("hidden");
        if (window.SmartMessBilling) {
          window.SmartMessBilling.activate();
        }
      } else {
        placeholderPanel.classList.remove("hidden");
        document.getElementById("placeholder-stage").textContent = tab.stage;
        document.getElementById("placeholder-title").textContent = tab.title;
        document.getElementById("placeholder-desc").textContent = tab.desc;
      }
    }

    renderTabs(currentUser.role, handleTabChange);

    if (currentUser.role === "ADMIN") {
      const form = document.getElementById("create-staff-form");
      const createBtn = document.getElementById("create-staff-btn");
      const staffAlert = document.getElementById("staff-alert");
      const refreshBtn = document.getElementById("refresh-users-btn");

      refreshBtn.addEventListener("click", loadStaffTable);
      await loadStaffTable();

      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        hideAlert(staffAlert);

        const payload = {
          username: form.username.value.trim(),
          full_name: form.full_name.value.trim(),
          password: form.password.value,
          role: form.role.value,
        };

        if (!payload.username || !payload.full_name || payload.password.length < 8) {
          showAlert(
            staffAlert,
            "Provide a username, full name, and a password of at least 8 characters."
          );
          return;
        }

        setButtonLoading(createBtn, true);
        try {
          const created = await api.apiFetch("/users/staff", {
            method: "POST",
            auth: true,
            body: payload,
          });
          showAlert(
            staffAlert,
            `Created ${created.role} account '${created.username}'.`,
            "success"
          );
          form.reset();
          await loadStaffTable();
        } catch (error) {
          showAlert(staffAlert, error.message || "Could not create account.");
        } finally {
          setButtonLoading(createBtn, false);
        }
      });
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    const page = document.body.dataset.page;
    if (page === "login") {
      initLoginPage();
    } else if (page === "dashboard") {
      initDashboardPage();
    }
  });
})();
