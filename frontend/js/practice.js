import { api } from "./api.js";
import { renderPortfolioHistoryChart } from "./charts.js";
import { initAppShell } from "./layout.js";
import { escapeHTML, formatINR, showToast } from "./utils.js";

let currentSymbol = "NIFTY50";
let currentQuotePrice = 0;

async function loadSymbols() {
  const res = await api.get("/lab/symbols/");
  if (res.is_synthetic) {
    document.getElementById("syntheticBanner").style.display = "flex";
  }
  const sel = document.getElementById("practiceSymbolSelect");
  sel.innerHTML = (res.symbols || [])
    .map((s) => `<option value="${escapeHTML(s.symbol)}" data-type="${escapeHTML(s.type || s.asset_type || "")}">${escapeHTML(s.symbol)} — ${escapeHTML(s.name)}</option>`)
    .join("");
  sel.value = currentSymbol;
  const opt = sel.selectedOptions[0];
  const badge = document.getElementById("practiceAssetBadge");
  if (badge) badge.style.display = opt?.dataset.type === "index" ? "inline-flex" : "none";
}

async function loadQuoteAndChart() {
  const res = await api.get(`/lab/quotes/?symbol=${encodeURIComponent(currentSymbol)}&mode=historical`);
  const q = res.quote;
  currentQuotePrice = Number(q.price);
  document.getElementById("pQuotePrice").textContent = formatINR(q.price);
  document.getElementById("pQuoteMeta").textContent = `${q.source} · As of ${q.as_of}`;
  document.getElementById("pChartTitle").textContent = `${q.symbol} (${q.source})`;

  const snapshots = (res.candles || []).map((c) => ({
    recorded_at: `${c.date}T15:30:00Z`,
    current_value: c.close,
  }));
  renderPortfolioHistoryChart("practiceChartBox", snapshots);
  updateEstimate();
}

function updateEstimate() {
  const qty = Number(document.getElementById("ordQty").value || 0);
  const val = qty * currentQuotePrice;
  document.getElementById("ordEstimate").textContent = `Est. Value: ${formatINR(val)} (excl. illustrative charges)`;
}

async function loadPaperState() {
  const state = await api.get("/lab/paper/state/");
  const acc = state.account;
  document.getElementById("simDateBadge").textContent = `Simulated Date: ${acc.sim_date}`;
  document.getElementById("pCash").textContent = formatINR(acc.virtual_cash);
  document.getElementById("pHoldingsVal").textContent = formatINR(acc.holdings_value);
  document.getElementById("pTotalVal").textContent = formatINR(acc.total_virtual_value);

  const posTbody = document.getElementById("pPositionsTbody");
  posTbody.innerHTML = state.positions.length
    ? state.positions
        .map((p) => {
          const cls = p.pnl > 0 ? "text-gain" : p.pnl < 0 ? "text-loss" : "";
          return `
            <tr>
              <td><strong>${escapeHTML(p.symbol)}</strong></td>
              <td class="table__num">${p.qty}</td>
              <td class="table__num">${formatINR(p.avg_price)}</td>
              <td class="table__num">${formatINR(p.current_price)}</td>
              <td class="table__num ${cls}">${formatINR(p.pnl, { showSign: true })}</td>
            </tr>
          `;
        })
        .join("")
    : `<tr><td colspan="5" class="text-muted" style="text-align:center;padding:16px;">No virtual positions yet.</td></tr>`;

  const ordTbody = document.getElementById("pOrdersTbody");
  ordTbody.innerHTML = state.orders.length
    ? state.orders
        .map((o) => {
          const actionBtn =
            o.status === "open"
              ? `<button type="button" class="btn btn--secondary btn--sm" data-cancel-ord="${o.id}">Cancel</button>`
              : o.status === "executed" && !o.journal
              ? `<button type="button" class="btn btn--secondary btn--sm" data-journal-ord="${o.id}">Add Journal</button>`
              : o.journal
              ? `<span class="text-muted" style="font-size:0.75rem;">${escapeHTML(o.journal.reason)}</span>`
              : "—";
          return `
            <tr>
              <td><strong>${escapeHTML(o.side)} ${o.qty} ${escapeHTML(o.symbol)}</strong><div class="text-muted" style="font-size:0.75rem;">${escapeHTML(o.order_type)} · ${escapeHTML(o.sim_date)}</div></td>
              <td><span class="badge badge--neutral">${escapeHTML(o.status)}</span></td>
              <td class="table__num">${o.fill_price ? formatINR(o.fill_price) : "—"}</td>
              <td>${actionBtn}</td>
            </tr>
          `;
        })
        .join("")
    : `<tr><td colspan="4" class="text-muted" style="text-align:center;padding:16px;">No virtual orders placed yet.</td></tr>`;

  ordTbody.querySelectorAll("[data-cancel-ord]").forEach((b) => {
    b.addEventListener("click", async () => {
      await api.post(`/lab/paper/orders/${b.dataset.cancelOrd}/cancel/`, {});
      showToast("Order cancelled.", "info");
      await loadPaperState();
    });
  });

  ordTbody.querySelectorAll("[data-journal-ord]").forEach((b) => {
    b.addEventListener("click", async () => {
      const reason = prompt("Why did you make this trade? (e.g., idea, news, chart, learning)");
      if (reason !== null) {
        await api.post(`/lab/paper/orders/${b.dataset.journalOrd}/journal/`, { reason, tags: ["learning"] });
        showToast("Journal note saved.", "success");
        await loadPaperState();
      }
    });
  });
}

document.getElementById("practiceSymbolSelect").addEventListener("change", async (e) => {
  currentSymbol = e.target.value;
  await loadQuoteAndChart();
});

document.getElementById("ordType").addEventListener("change", (e) => {
  document.getElementById("ordLimitWrap").style.display = e.target.value === "LIMIT" ? "flex" : "none";
  document.getElementById("ordTriggerWrap").style.display = e.target.value === "STOP_LOSS" ? "flex" : "none";
});

document.getElementById("ordQty").addEventListener("input", updateEstimate);

document.getElementById("orderForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = document.getElementById("ordSubmitBtn");
  const resBox = document.getElementById("ordResult");
  btn.disabled = true;
  try {
    const res = await api.post("/lab/paper/orders/", {
      symbol: currentSymbol,
      side: document.getElementById("ordSide").value,
      order_type: document.getElementById("ordType").value,
      qty: Number(document.getElementById("ordQty").value),
      limit_price: document.getElementById("ordLimitPrice").value || null,
      trigger_price: document.getElementById("ordTriggerPrice").value || null,
      idempotency_key: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    });
    resBox.innerHTML = `<div class="alert alert--gain"><span>Order #${res.order_id} (${res.status}).${res.nudges?.length ? " " + escapeHTML(res.nudges.join(" ")) : ""}</span></div>`;
    await loadPaperState();
  } catch (err) {
    resBox.innerHTML = `<div class="alert alert--loss"><span>${escapeHTML(err.message)}</span></div>`;
  } finally {
    btn.disabled = false;
  }
});

async function stepReplay(action, extra = {}) {
  try {
    await api.post("/lab/paper/replay/", { action, symbol: currentSymbol, ...extra });
    await Promise.all([loadQuoteAndChart(), loadPaperState()]);
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.getElementById("replayNextDayBtn").addEventListener("click", () => stepReplay("next_day"));
document.getElementById("replayNextWeekBtn").addEventListener("click", () => stepReplay("next_week"));
document.getElementById("replayJumpBtn").addEventListener("click", () => {
  const d = document.getElementById("replayJumpDate").value;
  if (d) stepReplay("jump_to_date", { date: d });
});
document.getElementById("resetPaperBtn").addEventListener("click", async () => {
  if (!confirm("Reset your virtual paper trading account back to ₹10,00,000?")) return;
  await api.post("/lab/paper/reset/", { starting_cash: 1000000 });
  showToast("Virtual account reset.", "success");
  await Promise.all([loadQuoteAndChart(), loadPaperState()]);
});
document.getElementById("addWatchlistBtn").addEventListener("click", async () => {
  await api.post("/lab/paper/watchlist/", { symbol: currentSymbol });
  showToast(`Added ${currentSymbol} to watchlist.`, "success");
});

initAppShell({ pageId: "practice", pageTitle: "Paper Trading (Virtual)" }).then(async (ok) => {
  if (!ok) return;
  await loadSymbols();
  await Promise.all([loadQuoteAndChart(), loadPaperState()]);
});
