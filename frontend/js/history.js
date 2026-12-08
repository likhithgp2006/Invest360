import { api } from "./api.js";
import { renderPortfolioHistoryChart } from "./charts.js";
import { initAppShell } from "./layout.js";
import { escapeHTML, formatDateTime, formatINR, showToast } from "./utils.js";

async function loadHistory() {
  try {
    const res = await api.get("/portfolio/history/");
    const snapshots = res.snapshots || [];
    renderPortfolioHistoryChart("historyChartBox", snapshots);

    const tbody = document.getElementById("historyTbody");
    if (!snapshots.length) {
      tbody.innerHTML = `<tr><td colspan="6" style="text-align:center;padding:24px;" class="text-muted">No snapshots recorded yet.</td></tr>`;
      return;
    }

    tbody.innerHTML = [...snapshots]
      .reverse()
      .map((s) => {
        const pnl = Number(s.unrealized_pnl);
        const cls = pnl > 0 ? "text-gain" : pnl < 0 ? "text-loss" : "";
        return `
          <tr>
            <td>${escapeHTML(formatDateTime(s.recorded_at))}</td>
            <td class="table__num">${s.accounts_count}</td>
            <td class="table__num">${s.holdings_count}</td>
            <td class="table__num">${formatINR(s.total_invested)}</td>
            <td class="table__num">${formatINR(s.current_value)}</td>
            <td class="table__num ${cls}">${formatINR(pnl, { showSign: true })}</td>
          </tr>
        `;
      })
      .join("");
  } catch (err) {
    showToast(err.message, "error");
  }
}

initAppShell({ pageId: "history", pageTitle: "Complete Investment History", onSynced: loadHistory }).then(
  (ok) => { if (ok) loadHistory(); }
);
