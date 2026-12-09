import { api } from "./api.js";
import { currentUser, logoutUser, requireAuth } from "./auth.js";
import { initThemeControls } from "./theme.js";
import { showToast, timeAgo } from "./utils.js";

export async function initAppShell({ pageId, pageTitle, onSynced = null }) {
  if (!requireAuth()) return false;

  const sidebarHost = document.getElementById("sidebarHost");
  const topbarHost = document.getElementById("topbarHost");

  const [sidebarHtml, topbarHtml] = await Promise.all([
    fetch("/components/sidebar.html", { cache: "no-store" }).then((r) => r.text()),
    fetch("/components/topbar.html", { cache: "no-store" }).then((r) => r.text()),
  ]);

  if (sidebarHost) sidebarHost.innerHTML = sidebarHtml;
  if (topbarHost) topbarHost.innerHTML = topbarHtml;

  // Highlight active nav link
  document.querySelectorAll(".sidebar__link[data-page]").forEach((el) => {
    el.classList.toggle("sidebar__link--active", el.dataset.page === pageId);
  });

  const titleEl = document.getElementById("topbarPageTitle");
  if (titleEl && pageTitle) titleEl.textContent = pageTitle;

  const user = currentUser();
  const userNameEl = document.getElementById("topbarUserName");
  if (userNameEl && user) {
    const identity = user.email || user.full_name || "Investor";
    userNameEl.textContent = `You are viewing: ${identity}`;
  }

  document.getElementById("sidebarLogoutBtn")?.addEventListener("click", logoutUser);

  initThemeControls();

  // Render Lucide icons if loaded
  if (window.lucide?.createIcons) {
    window.lucide.createIcons();
  }

  // Sync button in topbar
  const syncBtn = document.getElementById("topbarSyncBtn");
  syncBtn?.addEventListener("click", async () => {
    syncBtn.disabled = true;
    try {
      const res = await api.post("/brokers/sync-all/", {});
      const results = res.results || [];
      if (!results.length) {
        showToast("No OAuth broker accounts connected to sync.", "info");
      } else {
        const ok = results.filter((r) => r.status === "connected").length;
        const failed = results.length - ok;
        if (failed > 0) {
          showToast(`Synced ${ok} account(s); ${failed} require attention.`, "error");
        } else {
          showToast(`Synced ${ok} broker account(s) successfully.`, "success");
        }
      }
      updateTopbarSyncTime(new Date().toISOString());
      if (typeof onSynced === "function") await onSynced();
    } catch (err) {
      showToast(err.message || "Sync failed.", "error");
    } finally {
      syncBtn.disabled = false;
    }
  });

  return true;
}

export function updateTopbarSyncTime(isoTimestamp) {
  const el = document.getElementById("topbarSyncText");
  if (!el) return;
  el.textContent = isoTimestamp ? `Last synced ${timeAgo(isoTimestamp)}` : "Not synced yet";
}
