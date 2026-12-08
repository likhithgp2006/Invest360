import { api } from "./api.js";
import { renderBarChart } from "./charts.js";
import { initAppShell } from "./layout.js";
import { escapeHTML, formatINR, formatPercent, showToast } from "./utils.js";

async function loadPnL() {
  try {
    const data = await api.get("/portfolio/pnl/");
    document.getElementById("pnlInvested").textContent = data.holdings.length ? formatINR(data.total_invested) : "—";
    document.getElementById("pnlCurrent").textContent = data.holdings.length ? formatINR(data.current_value) : "—";
    document.getElementById("pnlUnrealized").textContent = data.holdings.length ? formatINR(data.unrealized_pnl, { showSign: true }) : "—";
    document.getElementById("pnlReturnPct").textContent = data.holdings.length ? `Overall return: ${formatPercent(data.overall_return_pct)}` : "No holdings yet";
    document.getElementById("pnlRealized").textContent = data.holdings.length || data.realized_trades_count ? formatINR(data.realized_pnl, { showSign: true }) : "—";
    document.getElementById("pnlTradesCount").textContent = `${data.realized_trades_count} sell trade(s) recorded`;

    const uCard = document.getElementById("pnlUnrealizedCard");
    uCard.classList.remove("kpi--gain", "kpi--loss");
    if (data.unrealized_pnl > 0) uCard.classList.add("kpi--gain");
    else if (data.unrealized_pnl < 0) uCard.classList.add("kpi--loss");

    const rCard = document.getElementById("pnlRealizedCard");
    rCard.classList.remove("kpi--gain", "kpi--loss");
    if (data.realized_pnl > 0) rCard.classList.add("kpi--gain");
    else if (data.realized_pnl < 0) rCard.classList.add("kpi--loss");

    const tbody = document.getElementById("pnlTbody");
    if (!data.holdings.length) {
      document.getElementById("pnlChartCard").style.display = "none";
      tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;padding:32px;" class="text-muted">No holdings available. <a href="/pages/accounts.html">Connect an account or upload a statement</a>.</td></tr>`;
      return;
    }

    document.getElementById("pnlChartCard").style.display = "block";
    const chartItems = data.holdings.slice(0, 15);
    renderBarChart("pnlBarChart", {
      labels: chartItems.map((h) => `${h.symbol} (${h.broker_name})`),
      values: chartItems.map((h) => h.unrealized_pnl),
      datasetLabel: "Unrealized P&L (INR)",
      colorBySign: true,
    });

    tbody.innerHTML = data.holdings
      .map((h) => {
        const cls = h.unrealized_pnl > 0 ? "text-gain" : h.unrealized_pnl < 0 ? "text-loss" : "";
        return `
          <tr>
            <td><strong>${escapeHTML(h.symbol)}</strong><div class="text-muted" style="font-size:0.75rem;">${escapeHTML(h.company)}</div></td>
            <td>${escapeHTML(h.broker_name)}</td>
            <td class="table__num">${Number(h.quantity).toLocaleString("en-IN")}</td>
            <td class="table__num">${formatINR(h.invested_value)}</td>
            <td class="table__num">${formatINR(h.current_value)}</td>
            <td class="table__num ${cls}">${h.price_available ? formatINR(h.unrealized_pnl, { showSign: true }) : '<span class="badge badge--warn">Price unavailable</span>'}</td>
            <td class="table__num ${cls}">${h.price_available ? formatPercent(h.return_pct) : "—"}</td>
          </tr>
        `;
      })
      .join("");
  } catch (err) {
    showToast(err.message, "error");
  }
}

initAppShell({ pageId: "pnl", pageTitle: "Profit & Loss Tracker", onSynced: loadPnL }).then((ok) => {
  if (ok) loadPnL();
});
