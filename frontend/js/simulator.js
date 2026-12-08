import { api } from "./api.js";
import { renderDonutChart } from "./charts.js";
import { initAppShell } from "./layout.js";
import { escapeHTML, formatINR, showToast } from "./utils.js";

let baseHoldings = [];
const deltas = new Map();

function computeClientSimulation() {
  if (!baseHoldings.length) return;

  let baseTotal = 0;
  let simTotal = 0;
  const bySector = new Map();
  const baseBySector = new Map();
  const byCompany = new Map();

  for (const h of baseHoldings) {
    const val = Number(h.current_value);
    const delta = deltas.get(h.symbol) || 0;
    const newVal = Math.max(0, val + delta);
    baseTotal += val;
    simTotal += newVal;

    baseBySector.set(h.sector, (baseBySector.get(h.sector) || 0) + val);
    bySector.set(h.sector, (bySector.get(h.sector) || 0) + newVal);
    byCompany.set(h.symbol, (byCompany.get(h.symbol) || 0) + newVal);
  }

  const netChange = simTotal - baseTotal;
  document.getElementById("simBaseTotal").textContent = formatINR(baseTotal);
  document.getElementById("simNewTotal").textContent = formatINR(simTotal);
  document.getElementById("simDeltaTotal").textContent = `Net change: ${formatINR(netChange, { showSign: true })}`;

  const sortedSectors = [...bySector.entries()]
    .filter(([, v]) => v > 0)
    .sort((a, b) => b[1] - a[1]);
  const baseTopSec = [...baseBySector.entries()].sort((a, b) => b[1] - a[1])[0];

  const topSec = sortedSectors[0];
  const topSecPct = topSec && simTotal > 0 ? (topSec[1] / simTotal) * 100 : 0;
  const baseTopSecPct = baseTopSec && baseTotal > 0 ? (baseTopSec[1] / baseTotal) * 100 : 0;

  document.getElementById("simTopSector").textContent = topSec ? `${topSecPct.toFixed(1)}%` : "—";
  document.getElementById("simBaseSector").textContent = topSec
    ? `${topSec[0]} (was ${baseTopSecPct.toFixed(1)}%)`
    : "—";

  const sortedComps = [...byCompany.entries()].filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1]);
  const topComp = sortedComps[0];
  const topCompPct = topComp && simTotal > 0 ? (topComp[1] / simTotal) * 100 : 0;
  document.getElementById("simTopStock").textContent = topComp ? `${topCompPct.toFixed(1)}%` : "—";
  document.getElementById("simHealthBadge").textContent = topComp ? `Largest: ${topComp[0]}` : "—";

  renderDonutChart("simSectorChart", {
    labels: sortedSectors.map(([sec, v]) => `${sec} (${simTotal > 0 ? ((v / simTotal) * 100).toFixed(1) : 0}%)`),
    values: sortedSectors.map(([, v]) => v),
    label: "Simulated Value (INR)",
  });

  document.getElementById("simTopList").innerHTML = sortedComps
    .slice(0, 6)
    .map(([sym, v]) => {
      const pct = simTotal > 0 ? (v / simTotal) * 100 : 0;
      return `
        <div style="display:flex;justify-content:space-between;font-size:0.8125rem;padding:4px 0;">
          <span>${escapeHTML(sym)}</span>
          <span class="mono">${formatINR(v)} (${pct.toFixed(1)}%)</span>
        </div>
      `;
    })
    .join("");
}

function renderSliders() {
  const host = document.getElementById("simSliders");
  host.innerHTML = baseHoldings
    .map((h) => {
      const val = Number(h.current_value);
      const maxDelta = Math.max(50000, Math.round(val * 2));
      const minDelta = -Math.round(val);
      const currentDelta = deltas.get(h.symbol) || 0;
      return `
        <div class="sim-row">
          <div>
            <strong>${escapeHTML(h.symbol)}</strong>
            <div class="text-muted" style="font-size:0.75rem;">${escapeHTML(h.sector)} · Current ${formatINR(val)}</div>
          </div>
          <input type="range" min="${minDelta}" max="${maxDelta}" step="500" value="${currentDelta}" data-sim-slider="${escapeHTML(h.symbol)}" aria-label="Simulate adjustment for ${escapeHTML(h.symbol)}" />
          <div class="mono" style="text-align:right;font-size:0.8125rem;" id="simVal_${escapeHTML(h.symbol)}">${formatINR(currentDelta, { showSign: true })}</div>
        </div>
      `;
    })
    .join("");

  host.querySelectorAll("[data-sim-slider]").forEach((slider) => {
    slider.addEventListener("input", () => {
      const sym = slider.dataset.simSlider;
      const d = Number(slider.value);
      deltas.set(sym, d);
      const lbl = document.getElementById(`simVal_${sym}`);
      if (lbl) lbl.textContent = formatINR(d, { showSign: true });
      document.getElementById("simServerStatus").textContent = "Live client-side preview";
      computeClientSimulation();
    });
  });
}

async function loadSimulator() {
  try {
    const res = await api.get("/portfolio/holdings/");
    // Consolidate holdings by symbol across brokers for simulation
    const bySym = new Map();
    for (const h of res.holdings || []) {
      const prev = bySym.get(h.symbol);
      if (prev) {
        prev.current_value += Number(h.current_value);
      } else {
        bySym.set(h.symbol, {
          symbol: h.symbol,
          company: h.company,
          sector: h.sector,
          current_value: Number(h.current_value),
        });
      }
    }
    baseHoldings = [...bySym.values()].sort((a, b) => b.current_value - a.current_value);
    deltas.clear();

    if (!baseHoldings.length) {
      document.getElementById("simEmpty").style.display = "block";
      document.getElementById("simWorkspace").style.display = "none";
      return;
    }

    document.getElementById("simEmpty").style.display = "none";
    document.getElementById("simWorkspace").style.display = "grid";
    renderSliders();
    computeClientSimulation();
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.getElementById("simResetBtn").addEventListener("click", () => {
  deltas.clear();
  renderSliders();
  computeClientSimulation();
});

document.getElementById("simVerifyBtn").addEventListener("click", async () => {
  const adjustments = [];
  deltas.forEach((delta_amount, symbol) => {
    if (delta_amount !== 0) adjustments.push({ symbol, delta_amount });
  });
  try {
    const res = await api.post("/portfolio/simulate/", { adjustments });
    const simHealth = res.simulated?.health_score;
    document.getElementById("simServerStatus").textContent = simHealth?.score != null
      ? `Verified on server · Simulated Health Score: ${simHealth.score}/100 (${simHealth.grade})`
      : "Verified on server";
    showToast("Simulation verified with backend analytics engine.", "success");
  } catch (err) {
    showToast(err.message, "error");
  }
});

initAppShell({ pageId: "simulator", pageTitle: "What-If Portfolio Simulator", onSynced: loadSimulator }).then(
  (ok) => { if (ok) loadSimulator(); }
);
