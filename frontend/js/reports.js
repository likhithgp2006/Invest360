import { api } from "./api.js";
import { initAppShell } from "./layout.js";
import { escapeHTML, formatDateTime, showToast } from "./utils.js";

const REPORT_DEFINITIONS = [
  { type: "complete", title: "Complete Investment Report", desc: "Consolidated overview, broker summary, sector allocation, and all holdings." },
  { type: "broker_wise", title: "Broker-Wise Investment Report", desc: "Breakdown of holdings and valuation per connected brokerage account." },
  { type: "pnl", title: "Profit & Loss Report", desc: "Purchase value, current market valuation, unrealized and realized P&L." },
  { type: "sector_wise", title: "Sector-Wise Allocation Report", desc: "Sector exposure percentages, invested capital, and sector returns." },
  { type: "monthly_performance", title: "Monthly Performance Report", desc: "Month-by-month portfolio progression from recorded PortfolioSnapshots." },
  { type: "tax_summary", title: "Consolidated Capital Gains Report", desc: "Sell transactions and realized gains summary across all accounts." },
];

async function downloadReport(reportType, fileFormat) {
  try {
    const res = await api.download("/reports/generate/", {
      report_type: reportType,
      file_format: fileFormat,
    });
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `invest360_${reportType}.${fileFormat}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    showToast(`Downloaded ${reportType} (${fileFormat.toUpperCase()}).`, "success");
    await loadReportsLog();
  } catch (err) {
    showToast(err.message || "Failed to generate report.", "error");
  }
}

function renderReportCards() {
  const grid = document.getElementById("reportCardsGrid");
  grid.innerHTML = REPORT_DEFINITIONS.map(
    (r) => `
    <article class="card broker-card">
      <div>
        <h3 style="margin-bottom:4px;">${escapeHTML(r.title)}</h3>
        <p class="text-muted" style="font-size:0.8125rem;">${escapeHTML(r.desc)}</p>
      </div>
      <div class="broker-card__actions">
        <button type="button" class="btn btn--primary btn--sm" data-gen-type="${r.type}" data-gen-fmt="pdf">Download PDF</button>
        <button type="button" class="btn btn--secondary btn--sm" data-gen-type="${r.type}" data-gen-fmt="xlsx">Download Excel</button>
      </div>
    </article>
  `
  ).join("");

  grid.querySelectorAll("[data-gen-type]").forEach((btn) => {
    btn.addEventListener("click", () => downloadReport(btn.dataset.genType, btn.dataset.genFmt));
  });
}

async function loadReportsLog() {
  try {
    const res = await api.get("/reports/");
    const reports = res.reports || [];
    const tbody = document.getElementById("reportsLogTbody");
    if (!reports.length) {
      tbody.innerHTML = `<tr><td colspan="4" style="text-align:center;padding:24px;" class="text-muted">No reports generated yet.</td></tr>`;
      return;
    }
    tbody.innerHTML = reports
      .map(
        (r) => `
      <tr>
        <td><strong>${escapeHTML(r.title)}</strong></td>
        <td><span class="badge badge--neutral">${escapeHTML(r.file_format.toUpperCase())}</span></td>
        <td class="table__num">${r.rows_count}</td>
        <td>${escapeHTML(formatDateTime(r.created_at))}</td>
      </tr>
    `
      )
      .join("");
  } catch (err) {
    showToast(err.message, "error");
  }
}

renderReportCards();
initAppShell({ pageId: "reports", pageTitle: "Reports & Export", onSynced: loadReportsLog }).then((ok) => {
  if (ok) loadReportsLog();
});
