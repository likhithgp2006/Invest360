import { api } from "./api.js";
import { renderDonutChart } from "./charts.js";
import { initAppShell } from "./layout.js";
import {
  animateCountUp,
  createTableController,
  escapeHTML,
  exportRowsToCSV,
  formatDateTime,
  formatINR,
  formatPercent,
  showToast,
} from "./utils.js";

let mfTable = null;
let allFunds = [];

async function loadMutualFunds() {
  try {
    const data = await api.get("/portfolio/mutual-funds/");
    const alertsEl = document.getElementById("mfAlerts");
    const emptyEl = document.getElementById("mfEmpty");
    const chartsRow = document.getElementById("mfChartsRow");
    const tableCard = document.getElementById("mfTableCard");

    if (data.is_empty) {
      document.getElementById("mfInvested").textContent = "—";
      document.getElementById("mfCurrent").textContent = "—";
      document.getElementById("mfPnl").textContent = "—";
      document.getElementById("mfReturn").textContent = "No mutual funds imported yet";
      document.getElementById("mfCounts").textContent = "0 / 0";
      alertsEl.innerHTML = "";
      emptyEl.style.display = "flex";
      chartsRow.style.display = "none";
      tableCard.style.display = "none";
      return;
    }

    emptyEl.style.display = "none";
    chartsRow.style.display = "grid";
    tableCard.style.display = "block";

    animateCountUp(document.getElementById("mfInvested"), data.total_invested, (v) => formatINR(v));
    animateCountUp(document.getElementById("mfCurrent"), data.current_value, (v) => formatINR(v));
    animateCountUp(document.getElementById("mfPnl"), data.unrealized_pnl, (v) => formatINR(v, { showSign: true }));
    document.getElementById("mfReturn").textContent = `Overall return: ${formatPercent(data.overall_return_pct)}`;
    const xirrTxt = data.overall_xirr !== null && data.overall_xirr !== undefined ? `${data.overall_xirr}%` : "—";
    document.getElementById("mfCounts").textContent = `${data.funds_count} / ${xirrTxt}`;
    document.getElementById("mfSipMeta").textContent = `${data.platforms_count} platform(s) · ${data.sip_count || 0} SIP / ${data.lumpsum_count || 0} Lump-sum`;

    const pnlCard = document.getElementById("mfPnlCard");
    pnlCard.classList.remove("kpi--gain", "kpi--loss");
    if (data.unrealized_pnl > 0) pnlCard.classList.add("kpi--gain");
    else if (data.unrealized_pnl < 0) pnlCard.classList.add("kpi--loss");

    if ((data.overlapping_schemes || []).length) {
      alertsEl.innerHTML = `
        <div class="alert alert--info">
          <span><strong>Overlapping Mutual Funds detected:</strong> ${data.overlapping_schemes.length} scheme(s) are held across multiple platforms (${data.overlapping_schemes.map((s) => escapeHTML(s.scheme_name)).join(", ")}).</span>
        </div>
      `;
    } else {
      alertsEl.innerHTML = "";
    }

    const platforms = data.platform_breakdown || [];
    renderDonutChart("mfPlatformChart", {
      labels: platforms.map((p) => `${p.account_label} (${p.share_pct}%)`),
      values: platforms.map((p) => p.current_value),
      label: "MF Value (INR)",
    });

    document.getElementById("mfPlatformCards").innerHTML = platforms
      .map((p) => {
        const cls = p.pnl > 0 ? "text-gain" : p.pnl < 0 ? "text-loss" : "";
        return `
          <div style="display:flex;justify-content:space-between;align-items:center;padding:10px 12px;border:1px solid var(--border-subtle);border-radius:var(--radius-md);">
            <div>
              <strong>${escapeHTML(p.account_label)}</strong>
              <div class="text-muted" style="font-size:0.75rem;">${escapeHTML(p.broker_name)} · ${p.funds_count} scheme(s) · ${p.share_pct}%</div>
            </div>
            <div style="text-align:right;">
              <strong class="mono">${formatINR(p.current_value)}</strong>
              <div class="mono ${cls}" style="font-size:0.75rem;">${formatINR(p.pnl, { showSign: true })}</div>
            </div>
          </div>
        `;
      })
      .join("");

    allFunds = data.funds || [];
    const platFilter = document.getElementById("mfPlatformFilter");
    const uniquePlats = [...new Set(allFunds.map((f) => f.account_label))].sort();
    platFilter.innerHTML = `<option value="">All Platforms</option>` +
      uniquePlats.map((p) => `<option value="${escapeHTML(p)}">${escapeHTML(p)}</option>`).join("");

    platFilter.onchange = () => {
      const v = platFilter.value;
      mfTable.setRows(v ? allFunds.filter((f) => f.account_label === v) : allFunds);
    };

    mfTable = createTableController({
      tbodyEl: document.getElementById("mfTbody"),
      paginationEl: document.getElementById("mfPagination"),
      searchInputEl: document.getElementById("mfSearch"),
      columns: [
        { key: "scheme_name" },
        { key: "account_label" },
        { key: "units", numeric: true },
        { key: "avg_nav", numeric: true },
        { key: "current_nav", numeric: true },
        { key: "invested_value", numeric: true },
        { key: "current_value", numeric: true },
        { key: "unrealized_pnl", numeric: true },
        { key: "return_pct", numeric: true },
        { key: "xirr", numeric: true },
      ],
      rows: allFunds,
      renderRow: (f) => {
        const cls = f.unrealized_pnl > 0 ? "text-gain" : f.unrealized_pnl < 0 ? "text-loss" : "";
        const navCell = f.price_available
          ? `<span>${formatINR(f.current_nav)}</span><div class="text-muted" style="font-size:0.6875rem;">${escapeHTML(formatDateTime(f.price_timestamp))}</div>`
          : `<span class="badge badge--warn">NAV unavailable</span>`;
        const metaParts = [f.mf_category, f.plan_type, f.folio_number ? `Folio ${f.folio_number}` : ""].filter(Boolean);
        return `
          <tr>
            <td>
              <strong>${escapeHTML(f.scheme_name)}</strong>
              ${metaParts.length ? `<div class="text-muted" style="font-size:0.75rem;">${escapeHTML(metaParts.join(" · "))}</div>` : ""}
              ${f.isin ? `<div class="text-muted" style="font-size:0.7rem;">ISIN: ${escapeHTML(f.isin)}</div>` : ""}
            </td>
            <td>${escapeHTML(f.account_label)}<div class="text-muted" style="font-size:0.75rem;">${escapeHTML(f.broker_name)}</div></td>
            <td class="table__num">${Number(f.units).toLocaleString("en-IN", { maximumFractionDigits: 4 })}</td>
            <td class="table__num">${formatINR(f.avg_nav)}</td>
            <td class="table__num">${navCell}</td>
            <td class="table__num">${formatINR(f.invested_value)}</td>
            <td class="table__num">${formatINR(f.current_value)}</td>
            <td class="table__num ${cls}">${f.price_available ? formatINR(f.unrealized_pnl, { showSign: true }) : "—"}</td>
            <td class="table__num ${cls}">${f.price_available ? formatPercent(f.return_pct) : "—"}</td>
            <td class="table__num">${f.xirr !== null && f.xirr !== undefined ? formatPercent(f.xirr) : "—"}</td>
          </tr>
        `;
      },
    });
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.getElementById("exportMfCsv").addEventListener("click", () => {
  const rows = (mfTable ? mfTable.getFilteredSorted() : allFunds).map((f) => [
    f.scheme_name,
    f.isin,
    f.account_label,
    f.broker_name,
    f.units,
    f.avg_nav,
    f.price_available ? f.current_nav : "NAV unavailable",
    f.invested_value,
    f.current_value,
    f.unrealized_pnl,
    f.return_pct,
  ]);
  exportRowsToCSV(
    "invest360_mutual_funds.csv",
    ["Scheme Name", "ISIN", "Platform", "Broker", "Units", "Avg NAV", "Current NAV", "Invested", "Current Value", "Unrealized P&L", "Return %"],
    rows
  );
});

initAppShell({ pageId: "mutual-funds", pageTitle: "Mutual Funds Across Platforms", onSynced: loadMutualFunds }).then(
  (ok) => { if (ok) loadMutualFunds(); }
);
