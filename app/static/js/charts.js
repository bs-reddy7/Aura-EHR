/* Chart.js rendering for <canvas data-aura-chart="<json-script-id>">.
   Data comes from a non-executable <script type="application/json"> block (CSP-safe).
   Colours are read from AURA CSS tokens and refreshed on theme change.
   Clinical data: straight segments between recorded points (no smoothing that could suggest
   intermediate values); null values are gaps (spanGaps: false), never zero. */
(function () {
  "use strict";
  if (typeof window.Chart !== "function") { return; }

  function token(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  }

  var charts = [];

  function build(canvas) {
    var source = document.getElementById(canvas.getAttribute("data-aura-chart"));
    if (!source) { return; }
    var spec;
    try { spec = JSON.parse(source.textContent); } catch (e) { return; }
    var accent = token("--aura-accent");
    var muted = token("--aura-text-muted");
    var border = token("--aura-border");
    var palette = [accent, token("--aura-info"), token("--aura-warning")];
    var chart = new window.Chart(canvas, {
      type: "line",
      data: {
        labels: spec.labels,
        datasets: spec.series.map(function (s, i) {
          return {
            label: s.label,
            data: s.values,
            borderColor: palette[i % palette.length],
            backgroundColor: palette[i % palette.length],
            borderWidth: 2,
            pointRadius: 3,
            tension: 0,
            spanGaps: false
          };
        })
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? false : { duration: 300 },
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: { labels: { color: muted, boxWidth: 10, font: { family: token("--aura-font") } } },
          tooltip: { enabled: true }
        },
        scales: {
          x: { ticks: { color: muted }, grid: { color: border } },
          y: { ticks: { color: muted }, grid: { color: border }, title: { display: !!spec.unit, text: spec.unit || "", color: muted } }
        }
      }
    });
    charts.push(chart);
  }

  document.querySelectorAll("canvas[data-aura-chart]").forEach(build);

  document.addEventListener("aura:themechange", function () {
    var muted = token("--aura-text-muted");
    var border = token("--aura-border");
    var palette = [token("--aura-accent"), token("--aura-info"), token("--aura-warning")];
    charts.forEach(function (chart) {
      chart.options.plugins.legend.labels.color = muted;
      ["x", "y"].forEach(function (axis) {
        chart.options.scales[axis].ticks.color = muted;
        chart.options.scales[axis].grid.color = border;
      });
      chart.options.scales.y.title.color = muted;
      chart.data.datasets.forEach(function (ds, i) {
        ds.borderColor = palette[i % palette.length];
        ds.backgroundColor = palette[i % palette.length];
      });
      chart.update("none");
    });
  });
})();
