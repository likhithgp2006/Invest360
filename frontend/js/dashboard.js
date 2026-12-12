import { api } from "./api.js";
import { renderDonutChart, renderPortfolioHistoryChart } from "./charts.js";
import { initAppShell, updateTopbarSyncTime } from "./layout.js";
import {
  animateCountUp,
  escapeHTML,
  formatINR,
  formatPercent,
  statusBadge,
  timeAgo,
} from "./utils.js";

async function loadDashboard() {
  const alertsEl = document.getElementById("dashboardAlerts");
  const emptyEl = document.getElementById("dashboardEmpty");
  const chipsCard = document.getElementById("brokerChipsCard");
  const chartsEl = document.getElementById("dashboardCharts");
  const insightsEl = document.getElementById("dashboardInsights");

  try {
    const data = await api.get("/portfolio/dashboard/");
    const s = data.summary;
    updateTopbarSyncTime(s.last_synced_at);

    // Clear skeleton classes
    ["kpiInvested", "kpiCurrent", "kpiPnl", "kpiCounts"].forEach((id) => {
      document.getElementById(id)?.classList.remove("skeleton", "skeleton--kpi");
    });

    // Partial failure / expired token / unavailable price alerts
    const alerts = [];
    const expired = (s.broker_summary || []).filter((b) => b.status === "token_expired");
    const failed = (s.broker_summary || []).filter((b) => b.status === "sync_failed");
    if (expired.length) {
      alerts.push(`
        <div class="alert alert--warn" role="alert">
          <div>
            <strong>Session expired for ${expired.map((b) => escapeHTML(b.broker_name)).join(", ")}.</strong>
            Holdings shown reflect the last successful sync.
            <a href="/pages/accounts.html" style="font-weight:700;margin-left:6px;">Reconnect now &rarr;</a>
          </div>
        </div>
      `);
    }
    if (failed.length) {
      alerts.push(`
        <div class="alert alert--loss" role="alert">
          <div>
            <strong>Sync failed for ${failed.map((b) => escapeHTML(b.broker_name)).join(", ")}.</strong>
            ${escapeHTML(failed[0].last_sync_error || "Temporary broker API error.")}
            <a href="/pages/accounts.html" style="font-weight:700;margin-left:6px;">Retry in Accounts &rarr;</a>
          </div>
        </div>
      `);
    }
    if (s.price_unavailable_count > 0) {
      alerts.push(`
        <div class="alert alert--info">
          <span>Live market price is unavailable for ${s.price_unavailable_count} holding(s); displaying last known valuation or cost basis.</span>
        </div>
      `);
    }
    alertsEl.innerHTML = alerts.join("");

    if (!s.has_holdings && (!s.broker_summary || s.broker_summary.length === 0)) {
      document.getElementById("kpiInvested").textContent = "—";
      document.getElementById("kpiCurrent").textContent = "—";
      document.getElementById("kpiPnl").textContent = "—";
      document.getElementById("kpiReturn").textContent = "No holdings synced yet";
      document.getElementById("kpiCounts").textContent = "0 / 0";
      document.getElementById("kpiRealized").textContent = "Connect a broker to begin";

      emptyEl.style.display = "flex";
      document.getElementById("assetSplitSection").style.display = "none";
      chipsCard.style.display = "none";
      chartsEl.style.display = "none";
      insightsEl.style.display = "none";
      return;
    }

    emptyEl.style.display = "none";
    document.getElementById("assetSplitSection").style.display = s.has_holdings ? "grid" : "none";
    chipsCard.style.display = "block";

    const st = s.stocks_summary || { count: 0, invested: 0, current_value: 0, unrealized_pnl: 0, return_pct: 0 };
    const mf = s.mutual_funds_summary || { count: 0, invested: 0, current_value: 0, unrealized_pnl: 0, return_pct: 0 };
    document.getElementById("splitStocksMeta").textContent = `${st.count} holding(s) · Invested ${formatINR(st.invested)}`;
    document.getElementById("splitStocksVal").textContent = formatINR(st.current_value);
    const stPnlEl = document.getElementById("splitStocksPnl");
    stPnlEl.textContent = `${formatINR(st.unrealized_pnl, { showSign: true })} (${formatPercent(st.return_pct)})`;
    stPnlEl.className = `mono ${st.unrealized_pnl > 0 ? "text-gain" : st.unrealized_pnl < 0 ? "text-loss" : ""}`;

    document.getElementById("splitMfMeta").textContent = `${mf.count} scheme(s) · Invested ${formatINR(mf.invested)}`;
    document.getElementById("splitMfVal").textContent = formatINR(mf.current_value);
    const mfPnlEl = document.getElementById("splitMfPnl");
    mfPnlEl.textContent = `${formatINR(mf.unrealized_pnl, { showSign: true })} (${formatPercent(mf.return_pct)})`;
    mfPnlEl.className = `mono ${mf.unrealized_pnl > 0 ? "text-gain" : mf.unrealized_pnl < 0 ? "text-loss" : ""}`;

    animateCountUp(document.getElementById("kpiInvested"), s.total_invested, (v) => formatINR(v));
    animateCountUp(document.getElementById("kpiCurrent"), s.current_value, (v) => formatINR(v));
    animateCountUp(document.getElementById("kpiPnl"), s.unrealized_pnl, (v) => formatINR(v, { showSign: true }));

    const pnlCard = document.getElementById("kpiPnlCard");
    pnlCard.classList.remove("kpi--gain", "kpi--loss");
    if (s.unrealized_pnl > 0) pnlCard.classList.add("kpi--gain");
    else if (s.unrealized_pnl < 0) pnlCard.classList.add("kpi--loss");

    document.getElementById("kpiReturn").textContent = `Overall return: ${formatPercent(s.overall_return_pct)}`;
    document.getElementById("kpiCounts").textContent = `${s.holdings_count} / ${s.accounts_count}`;
    document.getElementById("kpiRealized").textContent = `Realized P&L: ${formatINR(s.realized_pnl, { showSign: true })}`;

    // Broker chips
    document.getElementById("brokerChips").innerHTML = (s.broker_summary || [])
      .map(
        (b) => `
        <div class="broker-chip">
          <div>
            <strong>${escapeHTML(b.account_label)}</strong>
            <div class="text-muted" style="font-size:0.75rem;">
              ${formatINR(b.current_value)} · ${b.holdings_count} holdings · ${escapeHTML(timeAgo(b.last_synced_at))}
            </div>
          </div>
          ${statusBadge(b.status)}
        </div>
      `
      )
      .join("");

    if (!s.has_holdings) {
      chartsEl.style.display = "none";
      insightsEl.style.display = "none";
      emptyEl.style.display = "flex";
      return;
    }

    chartsEl.style.display = "grid";
    insightsEl.style.display = "grid";

    renderPortfolioHistoryChart("lwHistoryChart", data.snapshots || []);
    const sectors = data.sector_allocation || [];
    renderDonutChart("sectorDonutChart", {
      labels: sectors.map((x) => x.sector),
      values: sectors.map((x) => x.current_value),
      label: "Sector Value (INR)",
    });

    const obs = data.observations || [];
    document.getElementById("observationsList").innerHTML = obs.length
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
      : `<p class="text-muted">Sync or import more holdings to surface concentration and trend observations.</p>`;

    const hs = data.health_score;
    const healthEl = document.getElementById("healthPreview");
    if (!hs || hs.score === null) {
      healthEl.innerHTML = `<p class="text-muted">Insufficient holdings data to calculate Health Score.</p>`;
    } else {
      healthEl.innerHTML = `
        <div class="health-score-badge" style="margin-bottom:16px;">
          <span class="health-score-num">${hs.score}</span>
          <div>
            <span class="badge ${hs.score >= 75 ? "badge--gain" : hs.score >= 55 ? "badge--info" : "badge--warn"}">${escapeHTML(hs.grade)}</span>
            <div class="text-muted" style="font-size:0.75rem;margin-top:4px;">Top holding ${hs.top_company_pct}% · Top sector ${hs.top_sector_pct}%</div>
          </div>
        </div>
        <div style="display:flex;flex-direction:column;gap:10px;">
          ${(hs.factors || [])
            .map(
              (f) => `
            <div>
              <div style="display:flex;justify-content:space-between;font-size:0.8125rem;margin-bottom:4px;">
                <span>${escapeHTML(f.name)}</span>
                <span class="mono">${f.score} / ${f.max}</span>
              </div>
              <div class="progress"><div class="progress__bar" style="width:${Math.round((f.score / f.max) * 100)}%"></div></div>
              <div class="text-muted" style="font-size:0.75rem;margin-top:2px;">${escapeHTML(f.detail)}</div>
            </div>
          `
            )
            .join("")}
        </div>
      `;
    }
  } catch (err) {
    alertsEl.innerHTML = `<div class="alert alert--loss" role="alert">${escapeHTML(err.message || "Failed to load dashboard.")}</div>`;
  }
}

initAppShell({ pageId: "dashboard", pageTitle: "Unified Portfolio Dashboard", onSynced: loadDashboard }).then(
  async (ok) => {
    if (!ok) return;
    await loadDashboard();
    // Load Continue Learning card independently without touching portfolio numbers
    try {
      const course = await api.get("/learn/course/");
      const next = course.next_lesson;
      const card = document.getElementById("continueLearningCard");
      const body = document.getElementById("continueLearningBody");
      if (next && card && body) {
        card.style.display = "block";
        body.innerHTML = `
          <div>
            <strong>Level ${next.level}: ${escapeHTML(next.title)}</strong>
            <div class="text-muted" style="font-size:0.8125rem;">Estimated ${next.estimatedMinutes} min · Educational only</div>
          </div>
          <a href="/pages/lesson.html?id=${encodeURIComponent(next.id)}" class="btn btn--primary btn--sm">Resume Lesson</a>
        `;
      }
    } catch {
      // Non-blocking
    }
  }
);
