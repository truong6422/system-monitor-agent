/* Biểu đồ theo thời gian: diễn biến chung và diễn biến RAM từng ứng dụng.
   Đây là phần trả lời câu hỏi "máy đang tốt lên hay xấu đi", thứ mà một con số
   tại một thời điểm không bao giờ nói được. */

/* Vùng tô dưới đường — giúp mắt bắt được xu hướng nhanh hơn nét đường đơn */
function areaFill(color, opacity = 0.22) {
  return {
    color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
      { offset: 0, color: `${color}${Math.round(opacity * 255).toString(16).padStart(2, "0")}` },
      { offset: 1, color: `${color}00` },
    ]),
  };
}

function lineSeries(name, data, color, { area = false, unit = "%" } = {}) {
  return {
    name,
    type: "line",
    data,
    smooth: 0.35,
    symbol: "none",
    lineStyle: { width: 2, color },
    itemStyle: { color },
    areaStyle: area ? areaFill(color) : undefined,
    emphasis: { focus: "series" },
    tooltip: { valueFormatter: (v) => `${Number(v).toFixed(1)}${unit}` },
  };
}

/* ---------- Diễn biến chung: RAM / CPU / mượn ổ cứng ---------- */
function renderTimeline(points) {
  const chart = chartAt("chart-timeline");
  if (!chart) return;

  if (!points.length) {
    chart.clear();
    return;
  }

  const times = points.map((p) => fmtClock(p.at));

  chart.setOption({
    color: [C.accent, C.ok, C.warn],
    grid: { left: 44, right: 18, top: 34, bottom: 30 },
    legend: {
      data: ["Bộ nhớ RAM", "CPU", "Mượn ổ cứng"],
      textStyle: { color: C.dim, fontSize: 12 },
      icon: "roundRect",
      itemWidth: 11,
      itemHeight: 3,
      top: 0,
      right: 0,
    },
    tooltip: {
      ...TOOLTIP_BASE,
      trigger: "axis",
      axisPointer: { type: "line", lineStyle: { color: C.mute, type: "dashed" } },
    },
    xAxis: {
      type: "category",
      data: times,
      boundaryGap: false,
      axisLabel: { ...AXIS_LABEL, hideOverlap: true, interval: spacedTimeLabels(times) },
      axisLine: { lineStyle: { color: C.grid } },
      axisTick: { show: false },
    },
    yAxis: {
      type: "value",
      min: 0,
      max: 100,
      // Chỉ 4 mốc: 0/25/50/75/100 là đủ để ước lượng, nhiều hơn chỉ làm rối
      interval: 25,
      axisLabel: { ...AXIS_LABEL, formatter: "{value}%" },
      splitLine: SPLIT_LINE,
    },
    series: [
      lineSeries("Bộ nhớ RAM", points.map((p) => p.memory), C.accent, { area: true }),
      lineSeries("CPU", points.map((p) => p.cpu), C.ok, { area: true }),
      lineSeries("Mượn ổ cứng", points.map((p) => p.swap), C.warn),
    ],
  });
}

/* ---------- Diễn biến RAM từng ứng dụng ---------- */
function renderAppTrend(series) {
  const chart = chartAt("chart-app-trend");
  if (!chart) return;

  if (!series.length) {
    chart.clear();
    return;
  }

  // Các app được đo cùng thời điểm nên dùng chung trục thời gian của app đầu tiên
  const times = (series[0].points || []).map((p) => fmtClock(p.at));

  chart.setOption({
    color: SERIES_COLORS,
    grid: { left: 50, right: 16, top: 34, bottom: 28 },
    legend: {
      data: series.map((s) => s.name),
      textStyle: { color: C.dim, fontSize: 11.5 },
      icon: "roundRect",
      itemWidth: 11,
      itemHeight: 3,
      top: 0,
      type: "scroll",
    },
    tooltip: {
      ...TOOLTIP_BASE,
      trigger: "axis",
      valueFormatter: (v) => (v == null ? "—" : `${(v / 1024).toFixed(2)}GB`),
    },
    xAxis: {
      type: "category",
      data: times,
      boundaryGap: false,
      axisLabel: { ...AXIS_LABEL, hideOverlap: true, interval: spacedTimeLabels(times) },
      axisLine: { lineStyle: { color: C.grid } },
      axisTick: { show: false },
    },
    yAxis: {
      type: "value",
      axisLabel: { ...AXIS_LABEL, formatter: (v) => `${(v / 1024).toFixed(1)}GB` },
      splitLine: SPLIT_LINE,
    },
    series: series.map((s, index) => ({
      name: s.name,
      type: "line",
      data: (s.points || []).map((p) => p.memory_mb),
      smooth: 0.3,
      symbol: "none",
      lineStyle: { width: 2, color: SERIES_COLORS[index % SERIES_COLORS.length] },
      emphasis: { focus: "series" },
    })),
  });
}
