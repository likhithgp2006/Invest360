import { api, clearSession, setSession } from "./api.js";
import { initAppShell } from "./layout.js";
import { setThemeChoice } from "./theme.js";
import { showToast } from "./utils.js";

async function loadSettings() {
  try {
    const profile = await api.get("/auth/profile/");
    document.getElementById("profEmail").value = profile.email || "";
    document.getElementById("profName").value = profile.full_name || "";
    document.getElementById("profTheme").value = profile.preferred_theme || "system";
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.getElementById("profileForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const updated = await api.patch("/auth/profile/", {
      full_name: document.getElementById("profName").value.trim(),
      preferred_theme: document.getElementById("profTheme").value,
    });
    setSession(null, updated);
    setThemeChoice(updated.preferred_theme || "system");
    showToast("Profile updated.", "success");
  } catch (err) {
    showToast(err.message, "error");
  }
});

document.getElementById("passwordForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await api.post("/auth/change-password/", {
      current_password: document.getElementById("curPassword").value,
      new_password: document.getElementById("newPassword").value,
    });
    e.target.reset();
    showToast("Password updated.", "success");
  } catch (err) {
    showToast(err.message, "error");
  }
});

document.getElementById("deleteDataOnlyBtn").addEventListener("click", async () => {
  if (!confirm("Permanently delete ALL your connected broker tokens, holdings, transactions, snapshots, goals, and reports?")) return;
  try {
    await api.post("/auth/delete-all-data/", { delete_account: false });
    showToast("All investment data deleted.", "success");
  } catch (err) {
    showToast(err.message, "error");
  }
});

document.getElementById("deleteAccountBtn").addEventListener("click", async () => {
  if (!confirm("Permanently delete ALL your investment data AND close your Invest360 account? This cannot be undone.")) return;
  try {
    await api.post("/auth/delete-all-data/", { delete_account: true });
    clearSession();
    window.location.href = "/pages/register.html";
  } catch (err) {
    showToast(err.message, "error");
  }
});

initAppShell({ pageId: "settings", pageTitle: "Account Settings", onSynced: loadSettings }).then((ok) => {
  if (ok) loadSettings();
});
