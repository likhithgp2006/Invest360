import { api } from "./api.js";
import { initAppShell } from "./layout.js";
import { escapeHTML, formatINR, showToast } from "./utils.js";

const modal = document.getElementById("goalModal");
const openGoalModal = () => modal.classList.add("is-open");
const closeGoalModal = () => modal.classList.remove("is-open");

document.getElementById("newGoalBtn").addEventListener("click", openGoalModal);
document.getElementById("closeGoalModalBtn").addEventListener("click", closeGoalModal);
document.getElementById("cancelGoalBtn").addEventListener("click", closeGoalModal);

async function loadGoals() {
  try {
    const res = await api.get("/goals/");
    document.getElementById("goalsPortfolioSubtitle").textContent =
      `Progress is computed live from your synced portfolio (${formatINR(res.total_portfolio_value)} total)`;

    const grid = document.getElementById("goalsGrid");
    const goals = res.goals || [];
    if (!goals.length) {
      grid.innerHTML = `
        <div class="empty-state" style="grid-column:1 / -1;">
          <h3 class="empty-state__title">No investment goals created yet</h3>
          <p class="empty-state__desc">Add a goal like education, travel, or buying a house and link it to your real holdings or portfolio percentage.</p>
        </div>
      `;
      return;
    }

    grid.innerHTML = goals
      .map(
        (g) => `
        <article class="card broker-card">
          <div>
            <div class="broker-card__top">
              <div>
                <h3>${escapeHTML(g.title)}</h3>
                <span class="badge badge--neutral">${escapeHTML(g.category)}</span>
              </div>
              <span class="mono" style="font-weight:700;">${g.progress_pct}%</span>
            </div>
            <div class="progress" style="margin:12px 0;">
              <div class="progress__bar" style="width:${g.progress_pct}%"></div>
            </div>
            <div style="display:flex;justify-content:space-between;font-size:0.8125rem;">
              <span class="text-muted">Funded</span>
              <strong class="mono">${formatINR(g.current_amount)}</strong>
            </div>
            <div style="display:flex;justify-content:space-between;font-size:0.8125rem;margin-top:4px;">
              <span class="text-muted">Target</span>
              <span class="mono">${formatINR(g.target_amount)}</span>
            </div>
            <div style="display:flex;justify-content:space-between;font-size:0.8125rem;margin-top:4px;">
              <span class="text-muted">Remaining</span>
              <span class="mono">${formatINR(g.remaining_amount)}</span>
            </div>
            ${g.target_date ? `<div class="text-muted" style="font-size:0.75rem;margin-top:6px;">Target date: ${escapeHTML(g.target_date)}</div>` : ""}
          </div>
          <div class="broker-card__actions">
            <button type="button" class="btn btn--danger btn--sm" data-del-goal="${g.id}">Delete</button>
          </div>
        </article>
      `
      )
      .join("");

    grid.querySelectorAll("[data-del-goal]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await api.del(`/goals/${btn.dataset.delGoal}/`);
          showToast("Goal deleted.", "success");
          await loadGoals();
        } catch (err) {
          showToast(err.message, "error");
        }
      });
    });
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.getElementById("goalForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const symbolsRaw = document.getElementById("goalSymbols").value;
  const linked_symbols = symbolsRaw
    .split(",")
    .map((s) => s.trim().toUpperCase())
    .filter(Boolean);

  try {
    await api.post("/goals/", {
      title: document.getElementById("goalTitle").value.trim(),
      category: document.getElementById("goalCategory").value,
      target_amount: document.getElementById("goalTarget").value,
      target_date: document.getElementById("goalDate").value || null,
      allocation_pct: document.getElementById("goalPct").value || 0,
      linked_symbols,
    });
    closeGoalModal();
    e.target.reset();
    showToast("Goal created.", "success");
    await loadGoals();
  } catch (err) {
    showToast(err.message, "error");
  }
});

initAppShell({ pageId: "goals", pageTitle: "Goal-Based Tracking", onSynced: loadGoals }).then((ok) => {
  if (ok) loadGoals();
});
