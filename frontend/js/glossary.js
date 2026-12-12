import { api } from "./api.js";
import { initAppShell } from "./layout.js";
import { escapeHTML, showToast } from "./utils.js";

let allTerms = [];

function renderTerms(terms) {
  const list = document.getElementById("glossaryList");
  if (!terms.length) {
    list.innerHTML = `<p class="text-muted">No matching glossary terms.</p>`;
    return;
  }
  list.innerHTML = terms
    .map(
      (t) => `
      <article class="card" id="term_${escapeHTML(t.slug)}">
        <h3 style="margin-bottom:4px;">${escapeHTML(t.term)}</h3>
        <p style="font-weight:600;font-size:0.875rem;margin-bottom:6px;">${escapeHTML(t.short)}</p>
        <p class="text-secondary" style="font-size:0.8125rem;">${escapeHTML(t.long)}</p>
      </article>
    `
    )
    .join("");
}

async function loadGlossary() {
  try {
    const res = await api.get("/learn/glossary/");
    allTerms = (res.terms || []).sort((a, b) => a.term.localeCompare(b.term));

    const letters = [...new Set(allTerms.map((t) => t.term[0].toUpperCase()))];
    document.getElementById("glossaryAlpha").innerHTML =
      `<button type="button" class="btn btn--secondary btn--sm" data-alpha="">All</button>` +
      letters.map((ch) => `<button type="button" class="btn btn--secondary btn--sm" data-alpha="${ch}">${ch}</button>`).join("");

    document.getElementById("glossaryAlpha").querySelectorAll("button").forEach((btn) => {
      btn.addEventListener("click", () => {
        const a = btn.dataset.alpha;
        renderTerms(a ? allTerms.filter((t) => t.term.toUpperCase().startsWith(a)) : allTerms);
      });
    });

    renderTerms(allTerms);
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.getElementById("glossarySearch").addEventListener("input", (e) => {
  const q = e.target.value.trim().toLowerCase();
  renderTerms(
    q
      ? allTerms.filter(
          (t) =>
            t.term.toLowerCase().includes(q) ||
            t.short.toLowerCase().includes(q) ||
            t.long.toLowerCase().includes(q)
        )
      : allTerms
  );
});

initAppShell({ pageId: "glossary", pageTitle: "Glossary" }).then((ok) => {
  if (ok) loadGlossary();
});
