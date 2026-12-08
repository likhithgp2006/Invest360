// Fetch wrapper with JWT handling, automatic refresh, and 401 redirect to login

const ACCESS_KEY = "invest360_access_token";
const REFRESH_KEY = "invest360_refresh_token";
const USER_KEY = "invest360_user";

export function getApiBase() {
  if (window.INVEST360_API_BASE) return window.INVEST360_API_BASE.replace(/\/$/, "");
  // If served on Live Server / alternate port, point to Django on port 8000
  if (window.location.port && window.location.port !== "8000") {
    return `${window.location.protocol}//${window.location.hostname}:8000/api`;
  }
  return "/api";
}

export function getAccessToken() {
  return localStorage.getItem(ACCESS_KEY) || "";
}

export function getRefreshToken() {
  return localStorage.getItem(REFRESH_KEY) || "";
}

export function setSession(tokens, user) {
  if (tokens?.access) localStorage.setItem(ACCESS_KEY, tokens.access);
  if (tokens?.refresh) localStorage.setItem(REFRESH_KEY, tokens.refresh);
  if (user) localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function clearSession() {
  localStorage.removeItem(ACCESS_KEY);
  localStorage.removeItem(REFRESH_KEY);
  localStorage.removeItem(USER_KEY);
}

export function getStoredUser() {
  try {
    return JSON.parse(localStorage.getItem(USER_KEY) || "null");
  } catch {
    return null;
  }
}

async function tryRefreshToken() {
  const refresh = getRefreshToken();
  if (!refresh) return false;
  try {
    const res = await fetch(`${getApiBase()}/auth/refresh/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh }),
    });
    if (!res.ok) return false;
    const data = await res.json();
    if (data.access) {
      localStorage.setItem(ACCESS_KEY, data.access);
      if (data.refresh) localStorage.setItem(REFRESH_KEY, data.refresh);
      return true;
    }
    return false;
  } catch {
    return false;
  }
}

function extractErrorMessage(payload, status) {
  if (!payload) return `Request failed (HTTP ${status})`;
  if (typeof payload === "string") return payload;
  if (payload.detail) return payload.detail;
  if (Array.isArray(payload.non_field_errors) && payload.non_field_errors.length) {
    return payload.non_field_errors[0];
  }
  const firstKey = Object.keys(payload)[0];
  if (firstKey) {
    const val = payload[firstKey];
    if (Array.isArray(val) && val.length) return `${firstKey}: ${val[0]}`;
    if (typeof val === "string") return `${firstKey}: ${val}`;
  }
  return `Request failed (HTTP ${status})`;
}

async function request(method, path, { body = null, isFormData = false, rawResponse = false } = {}) {
  const url = `${getApiBase()}${path.startsWith("/") ? path : `/${path}`}`;
  const headers = {};
  const token = getAccessToken();
  if (token) headers["Authorization"] = `Bearer ${token}`;
  if (!isFormData && body !== null) headers["Content-Type"] = "application/json";

  const options = {
    method,
    headers,
    body: body === null ? undefined : isFormData ? body : JSON.stringify(body),
  };

  let res = await fetch(url, options);
  if (res.status === 401 && token) {
    const refreshed = await tryRefreshToken();
    if (refreshed) {
      headers["Authorization"] = `Bearer ${getAccessToken()}`;
      res = await fetch(url, { ...options, headers });
    } else {
      clearSession();
      if (!window.location.pathname.endsWith("login.html")) {
        window.location.href = "/pages/login.html";
      }
      throw new Error("Session expired. Please sign in again.");
    }
  }

  if (rawResponse) {
    if (!res.ok) {
      let errPayload = null;
      try { errPayload = await res.json(); } catch {}
      throw new Error(extractErrorMessage(errPayload, res.status));
    }
    return res;
  }

  let data = null;
  const text = await res.text();
  if (text) {
    try { data = JSON.parse(text); } catch { data = text; }
  }

  if (!res.ok) {
    if (res.status === 401 && !window.location.pathname.endsWith("login.html")) {
      clearSession();
      window.location.href = "/pages/login.html";
    }
    throw new Error(extractErrorMessage(data, res.status));
  }

  return data;
}

export const api = {
  get: (path) => request("GET", path),
  post: (path, body = {}) => request("POST", path, { body }),
  patch: (path, body = {}) => request("PATCH", path, { body }),
  put: (path, body = {}) => request("PUT", path, { body }),
  del: (path) => request("DELETE", path),
  upload: (path, formData) => request("POST", path, { body: formData, isFormData: true }),
  download: (path, body = {}) => request("POST", path, { body, rawResponse: true }),
};
