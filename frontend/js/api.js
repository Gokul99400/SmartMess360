(() => {
  function resolveApiBaseUrl() {
    if (window.SMARTMESS_API_URL) {
      const cleaned = String(window.SMARTMESS_API_URL).replace(/\/+$/, "");
      return cleaned.endsWith("/api/v1") ? cleaned : `${cleaned}/api/v1`;
    }
    const host = window.location.hostname || "localhost";
    const proto = window.location.protocol === "https:" ? "https:" : "http:";
    return `${proto}//${host}:8000/api/v1`;
  }

  const API_BASE_URL = resolveApiBaseUrl();
  const TOKEN_KEY = "smartmess_access_token";
  const USER_KEY = "smartmess_user";

  function getToken() {
    return window.localStorage.getItem(TOKEN_KEY);
  }

  function setAuthSession(token, user) {
    window.localStorage.setItem(TOKEN_KEY, token);
    if (user) {
      window.localStorage.setItem(USER_KEY, JSON.stringify(user));
    }
  }

  function clearAuthSession() {
    window.localStorage.removeItem(TOKEN_KEY);
    window.localStorage.removeItem(USER_KEY);
  }

  function extractErrorMessage(data, statusCode) {
    if (!data) {
      return `Request failed with HTTP ${statusCode}`;
    }
    if (typeof data.detail === "string") {
      return data.detail;
    }
    if (Array.isArray(data.detail) && data.detail.length > 0) {
      return data.detail.map((item) => item.msg || JSON.stringify(item)).join("; ");
    }
    return `Request failed with HTTP ${statusCode}`;
  }

  async function apiFetch(path, options = {}) {
    const { auth = false, headers = {}, body, ...rest } = options;
    const requestHeaders = {
      Accept: "application/json",
      ...headers,
    };

    if (body !== undefined && !(body instanceof FormData)) {
      requestHeaders["Content-Type"] = "application/json";
    }

    if (auth) {
      const token = getToken();
      if (token) {
        requestHeaders.Authorization = `Bearer ${token}`;
      }
    }

    const response = await fetch(`${API_BASE_URL}${path}`, {
      ...rest,
      headers: requestHeaders,
      body:
        body !== undefined && !(body instanceof FormData)
          ? JSON.stringify(body)
          : body,
    });

    let data = null;
    try {
      data = await response.json();
    } catch {
      data = null;
    }

    if (!response.ok) {
      const err = new Error(extractErrorMessage(data, response.status));
      err.status = response.status;
      err.data = data;
      throw err;
    }

    return data;
  }

  window.SmartMessAPI = {
    API_BASE_URL,
    getToken,
    setAuthSession,
    clearAuthSession,
    apiFetch,
  };

  window.SmartMessUI = {
    showAlert(el, message, kind = "error") {
      el.textContent = message;
      el.className = `alert alert-${kind}`;
      el.classList.remove("hidden");
    },
    hideAlert(el) {
      el.textContent = "";
      el.classList.add("hidden");
    },
    setButtonLoading(btn, isLoading) {
      btn.disabled = isLoading;
      btn.classList.toggle("is-loading", isLoading);
    },
    escapeHtml(text) {
      const div = document.createElement("div");
      div.textContent = String(text ?? "");
      return div.innerHTML;
    },
  };
})();
