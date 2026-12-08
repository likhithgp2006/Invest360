import { api } from "./api.js";
import { initAppShell } from "./layout.js";
import { escapeHTML, formatDateTime, formatINR, showToast } from "./utils.js";

let allTransactions = [];

function renderTimeline() {
  const typeVal = document.getElementById("tlTypeFilter").value;
  const srcVal = document.getElementById("tlSourceFilter").value;

  const filtered = allTransactions.filter((t) => {
    if (typeVal && t.tx_type !== typeVal) return false;
    if (srcVal === "confirmed" && !t.is_confirmed) return false;
    if (srcVal === "inferred" && t.is_confirmed) return false;
    return true;
  });

  const listEl = document.getElementById("timelineList");
  if (!filtered.length) {
    listEl.innerHTML = `
      <div class="empty-state">
        <h3 class="empty-state__title">No timeline events yet</h3>
        <p class="empty-state__desc">Upload a broker tradebook CSV in Accounts or run multiple broker syncs to track chronological buy/sell activity.</p>
        <a href="/pages/accounts.html#csvWizard" class="btn btn--primary">Upload Tradebook CSV</a>
      </div>
    `;
    return;
  }

  listEl.innerHTML = filtered
    .map((t) => {
      const txBadge =
        t.tx_type === "BUY"
          ? "badge--gain"
          : t.tx_type === "SELL"
          ? "badge--loss"
          : "badge--info";
      const srcBadge = t.is_confirmed
        ? `<span class="badge badge--info">Confirmed (${t.source === "broker_api" ? "Broker API" : "Statement"})</span>`
        : `<span class="badge badge--warn">Inferred from Snapshot</span>`;
      return `
        <article class="timeline__item">
          <div class="timeline__left">
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
              <span class="badge ${txBadge}">${escapeHTML(t.tx_type)}</span>
              <strong>${escapeHTML(t.symbol)}</strong>
              <span class="text-muted">${escapeHTML(t.company)}</span>
              ${srcBadge}
            </div>
            <div class="text-muted" style="font-size:0.8125rem;">
              ${escapeHTML(t.broker_name)} (${escapeHTML(t.account_label || t.broker_name)}) · ${escapeHTML(formatDateTime(t.executed_at))}
            </div>
            ${t.notes ? `<div class="text-secondary" style="font-size:0.75rem;">${escapeHTML(t.notes)}</div>` : ""}
          </div>
          <div class="timeline__right">
            <strong class="mono">${formatINR(t.total_amount)}</strong>
            <span class="text-muted mono" style="font-size:0.8125rem;">${Number(t.quantity).toLocaleString("en-IN")} &times; ${formatINR(t.price)}</span>
          </div>
        </article>
      `;
    })
    .join("");
}

async function loadTimeline() {
  try {
    const res = await api.get("/portfolio/timeline/");
    allTransactions = res.transactions || [];
    document.getElementById("timelineCounts").textContent = `${allTransactions.length} total event(s) · ${res.confirmed_count} confirmed · ${res.inferred_count} inferred`;
    renderTimeline();
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.getElementById("tlTypeFilter").addEventListener("change", renderTimeline);
document.getElementById("tlSourceFilter").addEventListener("change", renderTimeline);

initAppShell({ pageId: "timeline", pageTitle: "Investment Timeline", onSynced: loadTimeline }).then(
  (ok) => { if (ok) loadTimeline(); }
);
