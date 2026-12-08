// Shared formatting, XSS escaping, count-up animations, toasts, and table utilities

const inrFormatter = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 2,
});

const inrCompactFormatter = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

export function escapeHTML(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

export function formatINR(amount, { showSign = false, decimals = true } = {}) {
  if (amount === null || amount === undefined || Number.isNaN(Number(amount))) return "—";
  const num = Number(amount);
  const absFormatted = (decimals ? inrFormatter : inrCompactFormatter).format(Math.abs(num));
  if (num < 0) return `-${absFormatted}`;
  if (showSign && num > 0) return `+${absFormatted}`;
  return absFormatted;
}

export function formatPercent(val, { showSign = true } = {}) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
  const num = Number(val);
  const prefix = showSign && num > 0 ? "+" : "";
  return `${prefix}${num.toFixed(2)}%`;
}

export function formatDateTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function timeAgo(iso) {
  if (!iso) return "Never synced";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  const diffSec = Math.max(0, Math.floor((Date.now() - d.getTime()) / 1000));
  if (diffSec < 60) return "just now";
  const mins = Math.floor(diffSec / 60);
  if (mins < 60) return `${mins} min ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs} hr ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}

export function animateCountUp(el, targetValue, formatter = (v) => formatINR(v)) {
  if (!el) return;
  const target = Number(targetValue);
  if (Number.isNaN(target)) {
    el.textContent = "—";
    return;
  }
  const prefersReduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (prefersReduced || target === 0) {
    el.textContent = formatter(target);
    return;
  }
  const duration = 550;
  const start = performance.now();
  function frame(now) {
    const progress = Math.min(1, (now - start) / duration);
    const eased = 1 - Math.pow(1 - progress, 3);
    el.textContent = formatter(target * eased);
    if (progress < 1) {
      requestAnimationFrame(frame);
    } else {
      el.textContent = formatter(target);
    }
  }
  requestAnimationFrame(frame);
}

export function showToast(message, type = "info") {
  let container = document.getElementById("toastContainer");
  if (!container) {
    container = document.createElement("div");
    container.id = "toastContainer";
    container.className = "toast-container";
    container.setAttribute("aria-live", "polite");
    document.body.appendChild(container);
  }
  const toast = document.createElement("div");
  toast.className = `toast toast--${type}`;
  toast.innerHTML = `<span>${escapeHTML(message)}</span><button type="button" class="btn btn--sm btn--secondary" aria-label="Dismiss">&times;</button>`;
  toast.querySelector("button").addEventListener("click", () => toast.remove());
  container.appendChild(toast);
  setTimeout(() => toast.remove(), 5000);
}

export function exportRowsToCSV(filename, headers, rows) {
  const esc = (v) => `"${String(v ?? "").replaceAll('"', '""')}"`;
  const lines = [headers.map(esc).join(","), ...rows.map((r) => r.map(esc).join(","))];
  const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

export function statusBadge(status) {
  const map = {
    connected: { cls: "badge--gain", label: "Connected" },
    csv_only: { cls: "badge--info", label: "Statement Account" },
    token_expired: { cls: "badge--warn", label: "Token Expired" },
    sync_failed: { cls: "badge--loss", label: "Sync Failed" },
    disconnected: { cls: "badge--neutral", label: "Disconnected" },
    pending: { cls: "badge--warn", label: "Pending OAuth" },
  };
  const info = map[status] || { cls: "badge--neutral", label: status || "Unknown" };
  return `<span class="badge ${info.cls}">${escapeHTML(info.label)}</span>`;
}

/**
 * Reusable client-side table controller supporting search, filter, sort, pagination, and CSV export.
 */
export function createTableController({
  tbodyEl,
  paginationEl,
  searchInputEl,
  filterSelectEl,
  filterFn,
  columns,
  rows,
  pageSize = 15,
  emptyHtml = `<tr><td colspan="12" class="text-muted" style="text-align:center;padding:24px;">No matching records.</td></tr>`,
  renderRow,
}) {
  const state = {
    query: "",
    filterVal: "",
    sortKey: null,
    sortDir: "desc",
    page: 1,
    allRows: rows || [],
  };

  function getFilteredSorted() {
    let list = [...state.allRows];
    if (state.query) {
      const q = state.query.toLowerCase();
      list = list.filter((r) =>
        Object.values(r).some((v) => String(v ?? "").toLowerCase().includes(q))
      );
    }
    if (state.filterVal && filterFn) {
      list = list.filter((r) => filterFn(r, state.filterVal));
    }
    if (state.sortKey) {
      const col = columns.find((c) => c.key === state.sortKey);
      list.sort((a, b) => {
        const va = a[state.sortKey];
        const vb = b[state.sortKey];
        if (col?.numeric) {
          const na = Number(va ?? 0);
          const nb = Number(vb ?? 0);
          return state.sortDir === "asc" ? na - nb : nb - na;
        }
        return state.sortDir === "asc"
          ? String(va ?? "").localeCompare(String(vb ?? ""))
          : String(vb ?? "").localeCompare(String(va ?? ""));
      });
    }
    return list;
  }

  function render() {
    const filtered = getFilteredSorted();
    const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize));
    if (state.page > totalPages) state.page = totalPages;
    const startIdx = (state.page - 1) * pageSize;
    const pageRows = filtered.slice(startIdx, startIdx + pageSize);

    tbodyEl.innerHTML = pageRows.length ? pageRows.map(renderRow).join("") : emptyHtml;

    if (paginationEl) {
      paginationEl.innerHTML = `
        <span>Showing ${filtered.length ? startIdx + 1 : 0}–${Math.min(startIdx + pageSize, filtered.length)} of ${filtered.length}</span>
        <div style="display:flex;gap:8px;align-items:center;">
          <button type="button" class="btn btn--secondary btn--sm" data-page-nav="prev" ${state.page <= 1 ? "disabled" : ""}>Prev</button>
          <span>Page ${state.page} / ${totalPages}</span>
          <button type="button" class="btn btn--secondary btn--sm" data-page-nav="next" ${state.page >= totalPages ? "disabled" : ""}>Next</button>
        </div>
      `;
      paginationEl.querySelector('[data-page-nav="prev"]')?.addEventListener("click", () => {
        if (state.page > 1) { state.page--; render(); }
      });
      paginationEl.querySelector('[data-page-nav="next"]')?.addEventListener("click", () => {
        if (state.page < totalPages) { state.page++; render(); }
      });
    }
  }

  if (searchInputEl) {
    searchInputEl.addEventListener("input", (e) => {
      state.query = e.target.value.trim();
      state.page = 1;
      render();
    });
  }
  if (filterSelectEl) {
    filterSelectEl.addEventListener("change", (e) => {
      state.filterVal = e.target.value;
      state.page = 1;
      render();
    });
  }

  const tableEl = tbodyEl.closest("table");
  tableEl?.querySelectorAll("th[data-sort]").forEach((th) => {
    th.addEventListener("click", () => {
      const key = th.dataset.sort;
      if (state.sortKey === key) {
        state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
      } else {
        state.sortKey = key;
        state.sortDir = "desc";
      }
      render();
    });
  });

  render();
  return {
    setRows(newRows) {
      state.allRows = newRows || [];
      state.page = 1;
      render();
    },
    getFilteredSorted,
  };
}
