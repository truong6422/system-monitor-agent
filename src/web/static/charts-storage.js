/* Biểu đồ dung lượng ổ đĩa. Tách riêng vì đây là thông số duy nhất thay đổi
   theo ngày chứ không theo giây, và cách đọc cũng khác hẳn RAM/CPU. */

/* ---------- Dung lượng ổ đĩa ---------- */
function renderDisks(snapshot) {
  const chart = chartAt("chart-disks");
  if (!chart) return;

  const disks = snapshot.disks || [];
  if (!disks.length) {
    chart.clear();
    return;
  }

  // Đảo thứ tự vì trục y của ECharts đi từ dưới lên
  const ordered = [...disks].reverse();

  chart.setOption({
    // Lề phải phải đủ rộng cho nhãn "còn 539GB", nếu không chữ bị cắt cụt
    grid: { left: 74, right: 86, top: 12, bottom: 24 },
    tooltip: {
      ...TOOLTIP_BASE,
      trigger: "axis",
      axisPointer: { type: "shadow" },
      formatter: (params) => {
        const disk = ordered[params[0].dataIndex];
        return `Ổ ${disk.mount}<br/>Đã dùng <b>${disk.used_gb}GB</b> / ${disk.total_gb}GB`
             + `<br/>Còn trống <b>${disk.free_gb}GB</b>`;
      },
    },
    xAxis: {
      type: "value",
      min: 0,
      max: 100,
      axisLabel: { ...AXIS_LABEL, formatter: "{value}%" },
      splitLine: SPLIT_LINE,
    },
    yAxis: {
      type: "category",
      data: ordered.map((disk) => disk.mount),
      axisLabel: { ...AXIS_LABEL, fontSize: 12 },
      axisLine: { lineStyle: { color: C.grid } },
      axisTick: { show: false },
    },
    series: [
      {
        // Lớp nền thể hiện tổng dung lượng, để thấy phần trống còn bao nhiêu.
        // Nhãn gắn ở đây (cuối trục) thay vì ở thanh giá trị, nếu không nhãn sẽ
        // nằm chen ngay sau thanh màu và đè lên phần nền.
        type: "bar",
        silent: true,
        barGap: "-100%",
        barMaxWidth: 22,
        data: ordered.map(() => 100),
        itemStyle: { color: C.grid, borderRadius: 5 },
        label: {
          show: true,
          position: "right",
          color: C.dim,
          fontSize: 11.5,
          formatter: (p) => `còn ${ordered[p.dataIndex].free_gb.toFixed(0)}GB`,
        },
      },
      {
        type: "bar",
        barMaxWidth: 22,
        data: ordered.map((disk) => ({
          value: disk.percent,
          itemStyle: {
            color: colorForLevel(levelOf(disk.percent, 85, 93)),
            borderRadius: 5,
          },
        })),
        label: {
          show: true,
          position: "insideLeft",
          color: "#0b0d13",
          fontSize: 11,
          fontWeight: 600,
          formatter: (p) => (p.value >= 12 ? `${p.value.toFixed(0)}%` : ""),
        },
      },
    ],
  });
}
