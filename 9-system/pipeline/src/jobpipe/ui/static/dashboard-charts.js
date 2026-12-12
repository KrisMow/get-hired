// The Dashboard's charts (ticket 10). The figures come inlined as JSON (#chart-data),
// built by jobpipe/ui/charts.py; this only draws them, with the vendored ECharts.
// A chart with no figures has no container: the page shows its empty state instead.
(function () {
  "use strict";
  const source = document.getElementById("chart-data");
  if (!source || !window.echarts) return;
  const figures = JSON.parse(source.textContent);

  const css = getComputedStyle(document.documentElement);
  const token = (name, fallback) => css.getPropertyValue(name).trim() || fallback;
  const TEXT = token("--text", "#f1f5f4");
  const MUTED = token("--muted", "#9db4b9");
  const SURFACE = token("--panel", "#10303b");
  const RAISED = token("--panel-raised", "#153a46");
  const BORDER = token("--border", "rgba(94, 214, 224, 0.38)");
  const RED = token("--red", "#e5484d");
  const FONT = token("--font", "system-ui, sans-serif");
  const GRID = "rgba(157, 180, 185, 0.16)"; // hairline, one step off the surface
  const escape = echarts.format.encodeHTML;

  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const dayLabel = (iso) => {
    const [, month, day] = iso.split("-").map(Number);
    return `${day} ${months[month - 1]}`;
  };
  const localLabel = (iso) => {
    const moment = new Date(iso);
    const time = moment.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
    return `${moment.getDate()} ${months[moment.getMonth()]}, ${time}`;
  };
  const key = (colour) =>
    `<span style="display:inline-block;width:12px;height:2px;margin-right:6px;vertical-align:middle;background:${colour}"></span>`;

  const base = {
    animationDuration: 400,
    textStyle: { fontFamily: FONT, color: MUTED, fontSize: 13 },
    tooltip: {
      backgroundColor: RAISED, borderColor: BORDER, borderWidth: 1,
      textStyle: { color: TEXT, fontFamily: FONT, fontSize: 13 },
      extraCssText: "box-shadow: 0 4px 14px rgba(0,0,0,0.35); border-radius: 8px;",
    },
  };
  const axis = {
    axisLine: { lineStyle: { color: GRID } },
    axisTick: { show: false },
    axisLabel: { color: MUTED },
    splitLine: { lineStyle: { color: GRID, width: 1, type: "solid" } },
  };

  const drawn = [];
  function draw(id, option) {
    const element = document.getElementById(id);
    if (!element) return;
    const chart = echarts.init(element, null, { renderer: "svg" });
    chart.setOption(Object.assign({}, base, option, {
      tooltip: Object.assign({}, base.tooltip, option.tooltip || {}),
    }));
    drawn.push(chart);
    if (window.ResizeObserver) new ResizeObserver(() => chart.resize()).observe(element);
  }
  window.addEventListener("resize", () => drawn.forEach((chart) => chart.resize()));

  // Postings per day: stacked area, one colour per Source.
  const perDay = figures.per_day;
  draw("chart-per-day", {
    legend: {
      type: "scroll", top: 0, right: 0, icon: "circle", itemWidth: 10, itemHeight: 10,
      textStyle: { color: TEXT },
    },
    grid: { left: 8, right: 12, top: 34, bottom: 4, containLabel: true },
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "line", lineStyle: { color: MUTED, width: 1 } },
      formatter: (points) => {
        const rows = points.slice().reverse().map((point) =>
          `<div>${key(point.color)}<b>${point.value}</b> ${escape(point.seriesName)}</div>`);
        const total = points.reduce((sum, point) => sum + point.value, 0);
        return `<div style="color:${MUTED}">${escape(dayLabel(points[0].name))} · ${total} new</div>${rows.join("")}`;
      },
    },
    xAxis: Object.assign({}, axis, {
      type: "category", boundaryGap: false, data: perDay.days,
      splitLine: { show: false },
      axisLabel: { color: MUTED, formatter: dayLabel, interval: 6 },
    }),
    yAxis: Object.assign({}, axis, { type: "value", minInterval: 1, axisLine: { show: false } }),
    series: perDay.series.map((series) => ({
      name: series.label, type: "line", stack: "postings", data: series.counts,
      symbol: "none", lineStyle: { width: 2, color: series.colour },
      itemStyle: { color: series.colour },
      areaStyle: { color: series.colour, opacity: 0.45 },
      emphasis: { focus: "series" },
    })),
  });

  // Routing outcome: donut, the total in its middle.
  const routing = figures.routing;
  draw("chart-routing", {
    legend: {
      orient: "vertical", right: 0, top: "middle", icon: "circle", itemWidth: 10, itemHeight: 10,
      itemGap: 14, textStyle: { color: TEXT, fontSize: 14, lineHeight: 18 },
      formatter: (name) => {
        const slice = routing.slices.find((entry) => entry.label === name);
        const share = routing.total ? (100 * slice.count / routing.total).toFixed(1) : "0.0";
        return `${name}\n${slice.count} (${share}%)`;
      },
    },
    title: {
      text: String(routing.total), subtext: "total", left: "27%", top: "middle", textAlign: "center",
      textVerticalAlign: "middle", itemGap: 0,
      textStyle: { color: TEXT, fontSize: 24, fontWeight: 800, fontFamily: FONT },
      subtextStyle: { color: MUTED, fontSize: 14, fontFamily: FONT },
    },
    tooltip: {
      trigger: "item",
      formatter: (item) => `${key(item.color)}<b>${item.value}</b> ${escape(item.name)} · ${item.percent}%`,
    },
    series: [{
      type: "pie", radius: ["50%", "70%"], center: ["28%", "50%"], avoidLabelOverlap: true,
      label: { show: false }, labelLine: { show: false },
      itemStyle: { borderColor: SURFACE, borderWidth: 2, borderRadius: 4 },
      data: routing.slices.map((slice) => ({
        name: slice.label, value: slice.count, itemStyle: { color: slice.colour },
      })),
    }],
  });

  // Funnel: one bar per step, the count at its tip.
  const funnel = figures.funnel;
  draw("chart-funnel", {
    grid: { left: 8, right: 44, top: 6, bottom: 4, containLabel: true },
    tooltip: {
      trigger: "item",
      formatter: (item) => `<b>${item.value}</b> ${escape(item.name)}`,
    },
    xAxis: Object.assign({}, axis, { type: "value", show: false }),
    yAxis: Object.assign({}, axis, {
      type: "category", inverse: true, data: funnel.steps.map((step) => step.label),
      axisLabel: { color: TEXT, fontSize: 14 }, splitLine: { show: false },
    }),
    series: [{
      type: "bar", barMaxWidth: 22, data: funnel.steps.map((step) => step.count),
      itemStyle: { color: funnel.colour, borderRadius: [0, 4, 4, 0] },
      label: { show: true, position: "right", color: TEXT, fontSize: 14, fontWeight: 700 },
      showBackground: false,
    }],
  });

  // Agent cost per run: a line, a failed run's point in red.
  const cost = figures.cost;
  draw("chart-cost", {
    grid: { left: 8, right: 16, top: 14, bottom: 4, containLabel: true },
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "line", lineStyle: { color: MUTED, width: 1 } },
      formatter: (points) => {
        const run = cost.runs[points[0].dataIndex];
        const how = run.dry_run === true ? "dry run" : run.dry_run === false ? "live" : "";
        const outcome = run.ok ? "OK" : `failed ${escape(run.code || "")}`;
        return `<div style="color:${MUTED}">${escape(localLabel(run.ended))}</div>` +
          `<div>${key(cost.colour)}<b>€${run.cost_eur.toFixed(2)}</b> ${[how, outcome].filter(Boolean).join(" · ")}</div>`;
      },
    },
    xAxis: Object.assign({}, axis, {
      type: "category", data: cost.runs.map((run) => run.ended),
      splitLine: { show: false },
      axisLabel: { color: MUTED, formatter: (iso) => dayLabel(iso.slice(0, 10)), hideOverlap: true },
    }),
    yAxis: Object.assign({}, axis, {
      type: "value", axisLine: { show: false },
      axisLabel: { color: MUTED, formatter: (value) => value.toFixed(2) },
    }),
    series: [{
      type: "line", data: cost.runs.map((run) => ({
        value: run.cost_eur,
        itemStyle: { color: run.ok ? cost.colour : RED },
      })),
      lineStyle: { width: 2, color: cost.colour }, itemStyle: { color: cost.colour, borderColor: SURFACE, borderWidth: 2 },
      symbol: "circle", symbolSize: 10, showSymbol: true,
      areaStyle: { color: cost.colour, opacity: 0.08 },
    }],
  });
})();
