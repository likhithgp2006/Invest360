import { api } from "./api.js";
import { initAppShell } from "./layout.js";
import {
  createTableController,
  escapeHTML,
  exportRowsToCSV,
  formatDateTime,
  formatINR,
  formatPercent,
  showToast,
} from "./utils.js";

let tableCtrl = null;
let allHoldings = [];

async function loadHoldings() {
  try {
    const res = await api.get("/portfolio/holdings/");
    allHoldings = res.holdings || [];

    const brokers = [...new Set(allHoldings.map((h) => h.broker_name))].sort();
    const sectors = [...new Set(allHoldings.map((h) => h.sector))].sort();

    const assetSel = document.getElementById("holdingsAssetFilter");
    const brokerSel = document.getElementById("holdingsBrokerFilter");
    brokerSel.innerHTML = `<option value="">All Brokers</option>` +
      brokers.map((b) => `<option value="${escapeHTML(b)}">${escapeHTML(b)}</option>`).join("");

    const sectorSel = document.getElementById("holdingsSectorFilter");
    sectorSel.innerHTML = `<option value="">All Sectors</option>` +
      sectors.map((s) => `<option value="${escapeHTML(s)}">${escapeHTML(s)}</option>`).join("");

    const applyFilters = () => {
      const aVal = assetSel.value;
      const bVal = brokerSel.value;
      const sVal = sectorSel.value;
      const filtered = allHoldings.filter((h) => {
        const assetOk =
          !aVal ||
          (aVal === "MUTUAL_FUND" && h.asset_type === "mutual_fund") ||
          (aVal === "STOCK" && h.asset_type !== "mutual_fund");
        return assetOk && (!bVal || h.broker_name === bVal) && (!sVal || h.sector === sVal);
      });
      tableCtrl.setRows(filtered);
    };

    assetSel.onchange = applyFilters;
    brokerSel.onchange = applyFilters;
    sectorSel.onchange = applyFilters;

    tableCtrl = createTableController({
      tbodyEl: document.getElementById("holdingsTbody"),
      paginationEl: document.getElementById("holdingsPagination"),
      searchInputEl: document.getElementById("holdingsSearch"),
      columns: [
        { key: "symbol" },
        { key: "broker_name" },
        { key: "sector" },
        { key: "quantity", numeric: true },
        { key: "average_price", numeric: true },
        { key: "last_price", numeric: true },
        { key: "invested_value", numeric: true },
        { key: "current_value", numeric: true },
        { key: "unrealized_pnl", numeric: true },
        { key: "return_pct", numeric: true },
      ],
      rows: allHoldings,
      emptyHtml: `<tr><td colspan="10" style="text-align:center;padding:32px;" class="text-muted">No holdings yet. <a href="/pages/accounts.html">Connect a broker or upload a statement</a>.</td></tr>`,
      renderRow: (h) => {
        const pnlClass = h.unrealized_pnl > 0 ? "text-gain" : h.unrealized_pnl < 0 ? "text-loss" : "";
        const priceCell = h.price_available
          ? `<span>${formatINR(h.last_price)}</span><div class="text-muted" style="font-size:0.6875rem;">${escapeHTML(formatDateTime(h.price_timestamp))}</div>`
          : `<span class="badge badge--warn">Price unavailable</span>`;
        return `
          <tr>
            <td>
              <strong>${escapeHTML(h.symbol)}</strong>
              <div class="text-muted" style="font-size:0.75rem;">${escapeHTML(h.company)}${h.isin ? ` · ${escapeHTML(h.isin)}` : ""}</div>
            </td>
            <td>${escapeHTML(h.broker_name)}<div class="text-muted" style="font-size:0.75rem;">${escapeHTML(h.account_label || "")}</div></td>
            <td><span class="badge badge--neutral">${escapeHTML(h.sector)}</span></td>
            <td class="table__num">${Number(h.quantity).toLocaleString("en-IN")}</td>
            <td class="table__num">${formatINR(h.average_price)}</td>
            <td class="table__num">${priceCell}</td>
            <td class="table__num">${formatINR(h.invested_value)}</td>
            <td class="table__num">${formatINR(h.current_value)}</td>
            <td class="table__num ${pnlClass}">${h.price_available ? formatINR(h.unrealized_pnl, { showSign: true }) : "—"}</td>
            <td class="table__num ${pnlClass}">${h.price_available ? formatPercent(h.return_pct) : "—"}</td>
          </tr>
        `;
      },
    });
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.getElementById("exportHoldingsCsv").addEventListener("click", () => {
  const rows = (tableCtrl ? tableCtrl.getFilteredSorted() : allHoldings).map((h) => [
    h.symbol,
    h.isin,
    h.company,
    h.broker_name,
    h.sector,
    h.quantity,
    h.average_price,
    h.price_available ? h.last_price : "Price unavailable",
    h.invested_value,
    h.current_value,
    h.unrealized_pnl,
    h.return_pct,
  ]);
  exportRowsToCSV(
    "invest360_holdings.csv",
    ["Symbol", "ISIN", "Company", "Broker", "Sector", "Qty", "Avg Price", "Last Price", "Invested", "Current Value", "Unrealized P&L", "Return %"],
    rows
  );
});

initAppShell({ pageId: "holdings", pageTitle: "Consolidated Holdings", onSynced: loadHoldings }).then(
  (ok) => { if (ok) loadHoldings(); }
);
