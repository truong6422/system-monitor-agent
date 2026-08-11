/* Biểu đồ bóc tách hiện trạng: RAM đang đi đâu, từng nhân CPU.
   Trả lời câu hỏi "vì sao máy đang như thế này", khác với charts-timeline
   trả lời "máy đang tốt lên hay xấu đi". Ổ đĩa nằm ở charts-storage.js. */

/* ---------- RAM đang đi đâu ---------- */
function renderMemorySplit(snapshot) {
  const chart = chartAt("chart-memory-split");
  if (!chart) return;

  const totalMb = snapshot.memory.total_gb * 1024;
  const apps = (snapshot.top_apps || []).slice(0, 6);
  const listedMb = apps.reduce((sum, app) => sum + app.memory_mb, 0);
  const freeMb = snapshot.memory.available_gb * 1024;

  // Phần còn lại = tổng - (các app kể tên) - (đang trống). Đây là hàng trăm tiến
  // trình nhỏ cộng lại, gộp thành một lát cho gọn thay vì liệt kê hết.
  const otherMb = Math.max(totalMb - listedMb - freeMb, 0);

  const data = [
    ...apps.map((app) => ({ name: app.name, value: Math.round(app.memory_mb) })),
    { name: "Các thứ nhỏ khác", value: Math.round(otherMb), itemStyle: { color: C.mute } },
    // Lát "còn trống" để trần màu nền thì gần như tàng hình trên nền tối;
    // tô gạch chéo nhạt để vẫn phân biệt được mà không tranh sự chú ý với các app.
    {
      name: "Còn trống",
      value: Math.round(freeMb),
      itemStyle: {
        color: "#2f3648",
        decal: { symbol: "rect", dashArrayX: [1, 0], dashArrayY: [3, 4],
                 rotation: -Math.PI / 4, color: "rgba(154,163,186,.35)" },
      },
    },
  ].filter((item) => item.value > 0);

  const usedPct = snapshot.memory.percent;

  chart.setOption({
    color: SERIES_COLORS,
    tooltip: {
      ...TOOLTIP_BASE,
      trigger: "item",
      formatter: (p) => `${p.name}<br/><b>${(p.value / 1024).toFixed(2)}GB</b> · ${p.percent}%`,
    },
    // Con số giữa vòng tròn: nhìn phát biết đã dùng bao nhiêu, khỏi đọc chú thích.
    // Dùng title thay graphic vì title tự căn giữa theo cả hai trục, không bị
    // vòng donut cắt mất chữ như khi căn thủ công bằng toạ độ phần trăm.
    title: {
      text: `${usedPct.toFixed(0)}%`,
      subtext: `đã dùng trên ${snapshot.memory.total_gb.toFixed(0)}GB`,
      left: "33%",
      top: "40%",
      textAlign: "center",
      textStyle: {
        color: colorForLevel(levelOf(usedPct, 82, 92)),
        fontSize: 25,
        fontWeight: 700,
      },
      subtextStyle: { color: C.mute, fontSize: 11, align: "center" },
    },
    legend: {
      type: "scroll",
      orient: "vertical",
      right: 0,
      top: "center",
      itemWidth: 9,
      itemHeight: 9,
      textStyle: { color: C.dim, fontSize: 11.5 },
      formatter: (name) => (name.length > 18 ? `${name.slice(0, 17)}…` : name),
    },
    series: [{
      type: "pie",
      radius: ["52%", "76%"],
      center: ["33%", "50%"],
      avoidLabelOverlap: true,
      itemStyle: { borderColor: C.surface, borderWidth: 2, borderRadius: 4 },
      label: { show: false },
      emphasis: {
        label: {
          show: true,
          fontSize: 13,
          fontWeight: 600,
          color: C.text,
          formatter: (p) => `${p.name}\n${(p.value / 1024).toFixed(1)}GB`,
        },
      },
      data,
    }],
  });
}

/* ---------- Từng nhân CPU ---------- */
function renderCores(snapshot) {
  const chart = chartAt("chart-cores");
  if (!chart) return;

  const cores = snapshot.cpu.per_core || [];
  if (!cores.length) {
    chart.clear();
    return;
  }

  chart.setOption({
    grid: { left: 34, right: 14, top: 16, bottom: 26 },
    tooltip: {
      ...TOOLTIP_BASE,
      trigger: "axis",
      axisPointer: { type: "shadow" },
      formatter: (params) => `Nhân ${params[0].name}<br/><b>${params[0].value.toFixed(0)}%</b>`,
    },
    xAxis: {
      type: "category",
      data: cores.map((_, index) => index + 1),
      axisLabel: AXIS_LABEL,
      axisLine: { lineStyle: { color: C.grid } },
      axisTick: { show: false },
    },
    yAxis: {
      type: "value",
      min: 0,
      max: 100,
      interval: 25,
      axisLabel: { ...AXIS_LABEL, formatter: "{value}%" },
      splitLine: SPLIT_LINE,
    },
    series: [{
      type: "bar",
      data: cores.map((value) => ({
        value,
        // Mỗi cột tự đổi màu theo mức của chính nó — nhìn phát thấy nhân nào đang gồng
        itemStyle: { color: colorForLevel(levelOf(value, 70, 90)), borderRadius: [3, 3, 0, 0] },
      })),
      barMaxWidth: 26,
    }],
  });
}
