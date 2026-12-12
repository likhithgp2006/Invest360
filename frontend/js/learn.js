import { api } from "./api.js";
import { initAppShell } from "./layout.js";
import { escapeHTML, showToast } from "./utils.js";

async function loadLearnHub() {
  try {
    const data = await api.get("/learn/course/");

    if (data.next_lesson) {
      document.getElementById("learnNextCard").style.display = "block";
      document.getElementById("learnNextTitle").textContent =
        `Level ${data.next_lesson.level}: ${data.next_lesson.title} (${data.next_lesson.estimatedMinutes} min)`;
      document.getElementById("learnNextBtn").href =
        `/pages/lesson.html?id=${encodeURIComponent(data.next_lesson.id)}`;
    }

    const badges = data.badges || [];
    if (badges.length) {
      document.getElementById("learnBadgesCard").style.display = "block";
      document.getElementById("learnBadgesList").innerHTML = badges
        .map((b) => `<span class="badge badge--gain">${escapeHTML(b.title)}</span>`)
        .join("");
    }

    const host = document.getElementById("learnLevelsHost");
    host.innerHTML = (data.levels || [])
      .map((lvl) => {
        const lessonsHtml = (lvl.lessons || [])
          .map((l) => {
            const stBadge =
              l.status === "completed"
                ? `<span class="badge badge--gain">Completed</span>`
                : l.status === "in_progress"
                ? `<span class="badge badge--warn">In Progress</span>`
                : `<span class="badge badge--neutral">Not Started</span>`;
            return `
              <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;padding:12px;border:1px solid var(--border-subtle);border-radius:var(--radius-md);flex-wrap:wrap;">
                <div style="min-width:220px;flex:1;">
                  <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                    <strong>${escapeHTML(l.title)}</strong>
                    ${stBadge}
                  </div>
                  <p class="text-muted" style="font-size:0.8125rem;margin-top:2px;">${escapeHTML(l.summary)}</p>
                </div>
                <div style="display:flex;align-items:center;gap:10px;">
                  <span class="text-muted" style="font-size:0.75rem;">${l.estimatedMinutes} min</span>
                  <a href="/pages/lesson.html?id=${encodeURIComponent(l.id)}" class="btn btn--secondary btn--sm">
                    ${l.status === "completed" ? "Review" : "Open"}
                  </a>
                </div>
              </div>
            `;
          })
          .join("");

        return `
          <article class="card">
            <div class="card__header">
              <div>
                <h2 class="card__title">${escapeHTML(lvl.title)}</h2>
                <p class="card__subtitle">${escapeHTML(lvl.description)}</p>
              </div>
              <span class="mono" style="font-weight:700;">${lvl.completed_count}/${lvl.total_count} (${lvl.progress_pct}%)</span>
            </div>
            <div class="progress" style="margin-bottom:14px;">
              <div class="progress__bar" style="width:${lvl.progress_pct}%"></div>
            </div>
            <div style="display:flex;flex-direction:column;gap:8px;">
              ${lessonsHtml}
            </div>
          </article>
        `;
      })
      .join("");
  } catch (err) {
    showToast(err.message || "Failed to load Learn Hub.", "error");
  }
}

initAppShell({ pageId: "learn", pageTitle: "Invest360 Learn Hub" }).then((ok) => {
  if (ok) loadLearnHub();
});
