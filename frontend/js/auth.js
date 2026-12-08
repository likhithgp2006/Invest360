import { api, clearSession, getAccessToken, getRefreshToken, getStoredUser, setSession } from "./api.js";

export function requireAuth() {
  if (!getAccessToken()) {
    window.location.href = "/pages/login.html";
    return false;
  }
  return true;
}

export function redirectIfAuthenticated() {
  if (getAccessToken()) {
    window.location.href = "/pages/dashboard.html";
    return true;
  }
  return false;
}

export async function loginUser(email, password) {
  const data = await api.post("/auth/login/", { email, password });
  setSession(data.tokens, data.user);
  return data.user;
}

export async function registerUser({ full_name, email, password, privacy_accepted }) {
  const data = await api.post("/auth/register/", {
    full_name,
    email,
    password,
    privacy_accepted,
  });
  setSession(data.tokens, data.user);
  return data.user;
}

export async function logoutUser() {
  try {
    const refresh = getRefreshToken();
    if (getAccessToken()) {
      await api.post("/auth/logout/", { refresh });
    }
  } catch {
    // Best-effort token blacklist
  } finally {
    clearSession();
    window.location.href = "/pages/login.html";
  }
}

export function currentUser() {
  return getStoredUser();
}
