// Theme-aware Chart.js & TradingView Lightweight Charts wrappers
const chartRegistry = new Map();
const lwRegistry = new Map();

function readTokens() {
  const cs = getComputedStyle(document.documentElement);
  const g = (name, fallback) => cs.getPropertyValue(name).trim() || fallback;
  return {
    palette: [
      g("--chart-1", "#0f766e"),
      g("--chart-2", "#2563eb"),
      g("--chart-3", "#d97706"),
      g("--chart-4", "#7c3aed"),
      g("--chart-5", "#0891b2"),
      g("--chart-6", "#db2777"),
      g("--chart-7", "#65a30d"),
    ],
    grid: g("--chart-grid", "#e2e8f0"),
    text: g("--chart-text", "#475569"),
    surface: g("--bg-surface", "#ffffff"),
    brand: g("--brand-primary", "#0f766e"),
    gain: g("--gain-fg", "#047857"),
    loss: g("--loss-fg", "#be123c"),
  };
}

export function renderDonutChart(canvasId, { labels, values, label = "Allocation" }) {
  const canvas = document.getElementById(canvasId);
  if (!canvas || !window.Chart) return;
  const renderFn = () => {
    const t = readTokens();
    const prev = chartRegistry.get(canvasId);
    if (prev?.instance) prev.instance.destroy();

    const instance = new window.Chart(canvas, {
      type: "doughnut",
      data: {
        labels,
        datasets: [
          {
            label,
            data: values,
            backgroundColor: labels.map((_, i) => t.palette[i % t.palette.length]),
            borderColor: t.surface,
            borderWidth: 2,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: "64%",
        plugins: {
          legend: {
            position: "bottom",
            labels: { color: t.text, boxWidth: 12, padding: 12 },
          },
        },
      },
    });
    chartRegistry.set(canvasId, { instance, rerender: renderFn });
  };
  renderFn();
}

export function renderBarChart(canvasId, { labels, values, datasetLabel = "Value", colorBySign = false }) {
  const canvas = document.getElementById(canvasId);
  if (!canvas || !window.Chart) return;
  const renderFn = () => {
    const t = readTokens();
    const prev = chartRegistry.get(canvasId);
    if (prev?.instance) prev.instance.destroy();

    const colors = colorBySign
      ? values.map((v) => (Number(v) >= 0 ? t.gain : t.loss))
      : labels.map((_, i) => t.palette[i % t.palette.length]);

    const instance = new window.Chart(canvas, {
      type: "bar",
      data: {
        labels,
        datasets: [
          {
            label: datasetLabel,
            data: values,
            backgroundColor: colors,
            borderRadius: 6,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
        },
        scales: {
          x: { ticks: { color: t.text }, grid: { display: false } },
          y: { ticks: { color: t.text }, grid: { color: t.grid } },
        },
      },
    });
    chartRegistry.set(canvasId, { instance, rerender: renderFn });
  };
  renderFn();
}

export function renderPortfolioHistoryChart(containerId, snapshots) {
  const container = document.getElementById(containerId);
  if (!container || !window.LightweightCharts) return;

  const renderFn = () => {
    const t = readTokens();
    const prev = lwRegistry.get(containerId);
    if (prev?.chart) prev.chart.remove();
    container.innerHTML = "";

    if (!snapshots || !snapshots.length) {
      container.innerHTML = `<div class="empty-state" style="padding:48px 16px;"><p class="text-muted">Historical portfolio chart will appear after your first sync or statement import.</p></div>`;
      return;
    }

    const chart = window.LightweightCharts.createChart(container, {
      width: container.clientWidth,
      height: container.clientHeight || 280,
      layout: {
        background: { color: "transparent" },
        textColor: t.text,
      },
      grid: {
        vertLines: { color: t.grid },
        horzLines: { color: t.grid },
      },
      rightPriceScale: { borderColor: t.grid },
      timeScale: { borderColor: t.grid, timeVisible: true },
    });

    const areaSeries = chart.addAreaSeries({
      lineColor: t.brand,
      topColor: `${t.brand}44`,
      bottomColor: `${t.brand}05`,
      lineWidth: 2,
    });

    // Deduplicate ascending timestamps required by Lightweight Charts
    const seen = new Set();
    const points = [];
    for (const s of snapshots) {
      const ts = Math.floor(new Date(s.recorded_at).getTime() / 1000);
      if (!Number.isFinite(ts) || seen.has(ts)) continue;
      seen.add(ts);
      points.push({ time: ts, value: Number(s.current_value) });
    }
    points.sort((a, b) => a.time - b.time);
    areaSeries.setData(points);
    chart.timeScale().fitContent();

    const ro = new ResizeObserver(() => {
      if (container.clientWidth > 0) {
        chart.applyOptions({ width: container.clientWidth });
      }
    });
    ro.observe(container);
    lwRegistry.set(containerId, { chart, ro, rerender: renderFn });
  };

  renderFn();
}

// Re-render all active charts whenever theme toggles
window.addEventListener("invest360:themechange", () => {
  chartRegistry.forEach((entry) => entry.rerender?.());
  lwRegistry.forEach((entry) => entry.rerender?.());
});
