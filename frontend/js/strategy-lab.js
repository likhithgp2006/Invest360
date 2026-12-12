import { api } from "./api.js";
import { initAppShell } from "./layout.js";
import { escapeHTML, formatINR, formatPercent, showToast } from "./utils.js";

let btChartInst = null;
let consecutiveRuns = 0;

function renderParams() {
  const tpl = document.getElementById("btTemplate").value;
  const box = document.getElementById("btParamsBox");
  if (tpl === "ma_crossover") {
    box.innerHTML = `
      <div class="form-group"><label class="form-label" for="pFast">Fast SMA</label><input id="pFast" type="number" min="2" value="5" class="form-control" /></div>
      <div class="form-group"><label class="form-label" for="pSlow">Slow SMA</label><input id="pSlow" type="number" min="3" value="15" class="form-control" /></div>
    `;
  } else if (tpl === "rsi_reversion") {
    box.innerHTML = `
      <div class="form-group"><label class="form-label" for="pPeriod">RSI Period</label><input id="pPeriod" type="number" min="2" value="14" class="form-control" /></div>
      <div class="form-group"><label class="form-label" for="pOversold">Oversold / Overbought</label><div style="display:flex;gap:6px;"><input id="pOversold" type="number" value="30" class="form-control" /><input id="pOverbought" type="number" value="70" class="form-control" /></div></div>
    `;
  } else {
    box.innerHTML = `
      <div class="form-group"><label class="form-label" for="pLookback">Breakout Lookback (days)</label><input id="pLookback" type="number" min="2" value="10" class="form-control" /></div>
    `;
  }
}

function collectParams() {
  const tpl = document.getElementById("btTemplate").value;
  if (tpl === "ma_crossover") {
    return { fast: Number(document.getElementById("pFast").value), slow: Number(document.getElementById("pSlow").value) };
  }
  if (tpl === "rsi_reversion") {
    return {
      period: Number(document.getElementById("pPeriod").value),
      oversold: Number(document.getElementById("pOversold").value),
      overbought: Number(document.getElementById("pOverbought").value),
    };
  }
  return { lookback: Number(document.getElementById("pLookback").value) };
}

function renderEquityChart(data) {
  const canvas = document.getElementById("btChart");
  if (!canvas || !window.Chart) return;
  if (btChartInst) btChartInst.destroy();

  const cs = getComputedStyle(document.documentElement);
  const c1 = cs.getPropertyValue("--chart-1").trim() || "#0f766e";
  const c2 = cs.getPropertyValue("--chart-2").trim() || "#2563eb";
  const c3 = cs.getPropertyValue("--chart-3").trim() || "#d97706";
  const textCol = cs.getPropertyValue("--chart-text").trim() || "#475569";

  btChartInst = new window.Chart(canvas, {
    type: "line",
    data: {
      labels: data.equity_curve.map((p) => p.date),
      datasets: [
        { label: "Strategy", data: data.equity_curve.map((p) => p.value), borderColor: c1, tension: 0.2, pointRadius: 0 },
        { label: "Buy & Hold", data: data.buy_hold_curve.map((p) => p.value), borderColor: c2, tension: 0.2, pointRadius: 0 },
        { label: "Monthly SIP", data: data.sip_curve.map((p) => p.value), borderColor: c3, tension: 0.2, pointRadius: 0 },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { labels: { color: textCol } } },
      scales: { x: { ticks: { color: textCol } }, y: { ticks: { color: textCol } } },
    },
  });
}

async function loadSavedRuns() {
  const res = await api.get("/lab/runs/");
  const tbody = document.getElementById("btRunsTbody");
  const runs = res.runs || [];
  tbody.innerHTML = runs.length
    ? runs
        .map(
          (r) => `
        <tr>
          <td><strong>${escapeHTML(r.template)}</strong></td>
          <td>${escapeHTML(r.symbol)}</td>
          <td class="table__num">${formatPercent(r.metrics.total_return_pct)}</td>
          <td class="table__num">${r.metrics.max_drawdown_pct}%</td>
          <td class="table__num">${r.metrics.num_trades}</td>
          <td><button type="button" class="btn btn--danger btn--sm" data-del-run="${r.id}">Delete</button></td>
        </tr>
      `
        )
        .join("")
    : `<tr><td colspan="6" class="text-muted" style="text-align:center;padding:16px;">No saved runs yet.</td></tr>`;

  tbody.querySelectorAll("[data-del-run]").forEach((b) => {
    b.addEventListener("click", async () => {
      await api.del(`/lab/runs/${b.dataset.delRun}/`);
      showToast("Run deleted.", "info");
      await loadSavedRuns();
    });
  });
}

document.getElementById("btTemplate").addEventListener("change", renderParams);

document.getElementById("btForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = document.getElementById("btRunBtn");
  btn.disabled = true;
  try {
    const res = await api.post("/lab/backtest/", {
      template: document.getElementById("btTemplate").value,
      symbol: document.getElementById("btSymbol").value,
      starting_capital: Number(document.getElementById("btCapital").value),
      slippage_pct: Number(document.getElementById("btSlippage").value),
      include_charges: document.getElementById("btCharges").checked,
      params: collectParams(),
      save_run: true,
    });
    consecutiveRuns++;
    renderEquityChart(res);

    const m = res.metrics;
    const row = document.getElementById("btMetricsRow");
    row.style.display = "grid";
    row.innerHTML = `
      <article class="card kpi"><span class="kpi__label">Strategy Return</span><span class="kpi__value">${formatPercent(m.total_return_pct)}</span><span class="kpi__meta">Buy & Hold: ${formatPercent(m.buy_hold_return_pct)}</span></article>
      <article class="card kpi"><span class="kpi__label">CAGR / Max Drawdown</span><span class="kpi__value">${formatPercent(m.cagr_pct)}</span><span class="kpi__meta">Max DD: ${m.max_drawdown_pct}%</span></article>
      <article class="card kpi"><span class="kpi__label">Win Rate / Trades</span><span class="kpi__value">${m.win_rate_pct}%</span><span class="kpi__meta">${m.num_trades} trades · ${m.time_in_market_pct}% in market</span></article>
      <article class="card kpi"><span class="kpi__label">Charges Paid</span><span class="kpi__value">${formatINR(m.total_charges_paid)}</span><span class="kpi__meta">Monthly SIP: ${formatPercent(m.sip_return_pct)}</span></article>
    `;

    const warns = [...(res.warnings || [])];
    if (consecutiveRuns >= 3) {
      warns.push("Overfitting note: Changing parameters many times in a row can fit historical noise rather than a real edge.");
    }
    document.getElementById("btWarnings").innerHTML = warns
      .map((w) => `<div class="alert alert--warn"><span>${escapeHTML(w)}</span></div>`)
      .join("");

    await loadSavedRuns();
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    btn.disabled = false;
  }
});

renderParams();
initAppShell({ pageId: "strategy-lab", pageTitle: "Strategy Lab (Backtester)" }).then((ok) => {
  if (ok) loadSavedRuns();
});
