import { api } from "./api.js";
import { initAppShell } from "./layout.js";
import { escapeHTML, formatINR, showToast } from "./utils.js";

async function loadDuplicates() {
  try {
    const data = await api.get("/portfolio/duplicates/");
    document.getElementById("dupCount").textContent = String(data.count || 0);
    document.getElementById("dupValue").textContent = formatINR(data.total_overlapping_value || 0);

    const listEl = document.getElementById("duplicatesList");
    if (!data.duplicates || !data.duplicates.length) {
      listEl.innerHTML = `
        <section class="card empty-state">
          <h2 class="empty-state__title">No duplicate holdings detected</h2>
          <p class="empty-state__desc">When the same stock or ISIN is held across two or more broker accounts, Invest360 highlights the combined exposure here.</p>
        </section>
      `;
      return;
    }

    listEl.innerHTML = data.duplicates
      .map(
        (d) => `
        <article class="card">
          <div class="card__header">
            <div>
              <h2 class="card__title">${escapeHTML(d.symbol)} — ${escapeHTML(d.company)}</h2>
              <p class="card__subtitle">
                ${d.isin ? `ISIN: ${escapeHTML(d.isin)} · ` : ""}${escapeHTML(d.sector)} · Held in ${d.accounts_count} account(s)
              </p>
            </div>
            <div style="text-align:right;">
              <strong class="mono">${formatINR(d.total_current_value)}</strong>
              <div class="text-muted" style="font-size:0.75rem;">${d.portfolio_weight_pct}% of total portfolio</div>
            </div>
          </div>

          <div class="table-wrap">
            <table class="table">
              <thead>
                <tr>
                  <th scope="col">Broker</th>
                  <th scope="col">Account</th>
                  <th scope="col" class="table__num">Qty</th>
                  <th scope="col" class="table__num">Avg Price</th>
                  <th scope="col" class="table__num">Invested</th>
                  <th scope="col" class="table__num">Current Value</th>
                  <th scope="col" class="table__num">Share of Position</th>
                </tr>
              </thead>
              <tbody>
                ${d.breakdown
                  .map(
                    (b) => `
                  <tr>
                    <td><strong>${escapeHTML(b.broker_name)}</strong></td>
                    <td>${escapeHTML(b.account_label)}</td>
                    <td class="table__num">${Number(b.quantity).toLocaleString("en-IN")}</td>
                    <td class="table__num">${formatINR(b.average_price)}</td>
                    <td class="table__num">${formatINR(b.invested_value)}</td>
                    <td class="table__num">${formatINR(b.current_value)}</td>
                    <td class="table__num">${b.share_of_holding_pct}%</td>
                  </tr>
                `
                  )
                  .join("")}
              </tbody>
            </table>
          </div>
        </article>
      `
      )
      .join("");
  } catch (err) {
    showToast(err.message, "error");
  }
}

initAppShell({ pageId: "duplicates", pageTitle: "Duplicate Investment Detector", onSynced: loadDuplicates }).then(
  (ok) => { if (ok) loadDuplicates(); }
);
