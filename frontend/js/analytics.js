import { api } from "./api.js";
import { renderBarChart, renderDonutChart } from "./charts.js";
import { initAppShell } from "./layout.js";
import { escapeHTML, formatINR, showToast } from "./utils.js";

async function loadAnalytics() {
  try {
    const data = await api.get("/portfolio/analytics/");
    const hl = document.getElementById("analyticsHighlights");
    const empty = document.getElementById("analyticsEmpty");
    const charts = document.getElementById("analyticsCharts");
    const bottom = document.getElementById("analyticsBottom");

    if (data.is_empty) {
      hl.innerHTML = "";
      empty.style.display = "block";
      charts.style.display = "none";
      bottom.style.display = "none";
      return;
    }

    empty.style.display = "none";
    charts.style.display = "grid";
    bottom.style.display = "grid";

    const hc = data.highest_company;
    const hs = data.highest_sector;
    const hb = data.highest_broker;

    hl.innerHTML = `
      <article class="card kpi">
        <span class="kpi__label">Largest Company Holding</span>
        <span class="kpi__value">${hc ? escapeHTML(hc.symbol) : "—"}</span>
        <span class="kpi__meta">${hc ? `${formatINR(hc.current_value)} (${hc.share_pct}% of portfolio)` : "—"}</span>
      </article>
      <article class="card kpi">
        <span class="kpi__label">Highest Sector Exposure</span>
        <span class="kpi__value" style="font-size:1.2rem;">${hs ? escapeHTML(hs.sector) : "—"}</span>
        <span class="kpi__meta">${hs ? `${formatINR(hs.current_value)} (${hs.share_pct}% allocation)` : "—"}</span>
      </article>
      <article class="card kpi">
        <span class="kpi__label">Primary Broker</span>
        <span class="kpi__value" style="font-size:1.2rem;">${hb ? escapeHTML(hb.broker_name) : "—"}</span>
        <span class="kpi__meta">${hb ? `${formatINR(hb.current_value)} (${hb.share_pct}% across ${hb.holdings_count} holdings)` : "—"}</span>
      </article>
    `;

    renderDonutChart("anSectorChart", {
      labels: data.sector_allocation.map((s) => `${s.sector} (${s.share_pct}%)`),
      values: data.sector_allocation.map((s) => s.current_value),
      label: "Sector Value (INR)",
    });

    renderBarChart("anBrokerChart", {
      labels: data.broker_allocation.map((b) => b.account_label || b.broker_name),
      values: data.broker_allocation.map((b) => b.current_value),
      datasetLabel: "Broker Portfolio Value (INR)",
    });

    const health = data.health_score;
    document.getElementById("anHealthBox").innerHTML = health && health.score !== null
      ? `
        <div class="health-score-badge" style="margin-bottom:14px;">
          <span class="health-score-num">${health.score} / 100</span>
          <span class="badge ${health.score >= 75 ? "badge--gain" : health.score >= 55 ? "badge--info" : "badge--warn"}">${escapeHTML(health.grade)}</span>
        </div>
        <div style="display:flex;flex-direction:column;gap:12px;">
          ${health.factors
            .map(
              (f) => `
            <div>
              <div style="display:flex;justify-content:space-between;font-size:0.875rem;">
                <strong>${escapeHTML(f.name)}</strong>
                <span class="mono">${f.score} / ${f.max}</span>
              </div>
              <div class="progress" style="margin:4px 0;"><div class="progress__bar" style="width:${Math.round((f.score / f.max) * 100)}%"></div></div>
              <p class="text-muted" style="font-size:0.75rem;">${escapeHTML(f.detail)}</p>
            </div>
          `
            )
            .join("")}
        </div>
      `
      : `<p class="text-muted">Insufficient holdings to score.</p>`;

    const obs = data.observations || [];
    document.getElementById("anObservations").innerHTML = obs.length
      ? obs
          .map(
            (o) => `
          <div class="observation observation--${escapeHTML(o.severity)}">
            <div class="observation__title">${escapeHTML(o.title)}</div>
            <div class="observation__msg">${escapeHTML(o.message)}</div>
          </div>
        `
          )
          .join("")
      : `<p class="text-muted">No concentration warnings detected.</p>`;
  } catch (err) {
    showToast(err.message, "error");
  }
}

initAppShell({ pageId: "analytics", pageTitle: "Investment Analytics", onSynced: loadAnalytics }).then(
  (ok) => { if (ok) loadAnalytics(); }
);
