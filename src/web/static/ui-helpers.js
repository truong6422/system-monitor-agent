/* Hằng số, tiện ích và cấu hình ECharts dùng chung.
   Nạp đầu tiên, trước các file render-* và charts-*. */

const LEVEL_ICON = { ok: "✅", warning: "⚠️", critical: "🔴" };
const LEVEL_TEXT = { ok: "Bình thường", warning: "Đang căng", critical: "Quá tải" };

/* Bảng màu — khớp với biến CSS để biểu đồ và giao diện là một khối thống nhất */
const C = {
  ok: "#3ddc91",
  warn: "#ffb340",
  crit: "#ff5f6d",
  accent: "#6ea8fe",
  accent2: "#b98bff",
  text: "#e8eaf0",
  dim: "#9aa3ba",
  mute: "#667088",
  grid: "#232939",
  surface: "#151926",
};

/* Màu cho từng app trong biểu đồ tròn/đường — đủ tương phản trên nền tối */
const SERIES_COLORS = [
  "#6ea8fe", "#b98bff", "#3ddc91", "#ffb340",
  "#ff8fa3", "#4dd0e1", "#f6c344", "#9aa3ba",
];

const $ = (id) => document.getElementById(id);

/* Chọn màu theo mức — dùng chung cho mọi thanh đo. */
function levelOf(value, warn, crit) {
  if (value >= crit) return "critical";
  if (value >= warn) return "warning";
  return "ok";
}

function colorForLevel(level) {
  return { ok: C.ok, warning: C.warn, critical: C.crit }[level] || C.accent;
}

function fmtTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? "—"
    : d.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

/* Nhãn trục thời gian: chỉ giờ:phút, giây làm trục rối mà không thêm thông tin */
function fmtClock(iso) {
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? ""
    : d.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" });
}

function fmtGB(mb) {
  return `${(mb / 1024).toFixed(1)}GB`;
}

/**
 * Giãn nhãn trục thời gian ra cho dễ đọc.
 *
 * Đo mỗi 5 giây nghĩa là 12 điểm rơi vào cùng một phút; để nguyên thì trục hiện
 * "15:52" mười hai lần liền nhau. Lọc trùng thôi vẫn chưa đủ — với khoảng 24 giờ
 * sẽ có 1440 nhãn chồng lên nhau. Nên chỉ giữ khoảng `target` nhãn, phân bố đều.
 *
 * Trả về hàm hợp với axisLabel.interval của ECharts.
 */
function spacedTimeLabels(times, target = 10) {
  // Vị trí đầu tiên của mỗi mốc phút khác nhau
  const firstOfMinute = [];
  times.forEach((t, i) => {
    if (i === 0 || t !== times[i - 1]) firstOfMinute.push(i);
  });

  const step = Math.max(1, Math.ceil(firstOfMinute.length / target));
  const keep = new Set(firstOfMinute.filter((_, order) => order % step === 0));
  return (index) => keep.has(index);
}

/* ---------- ECharts ---------- */

/* Giữ tham chiếu để cập nhật thay vì vẽ lại từ đầu — vẽ lại làm biểu đồ nháy. */
const charts = {};

/**
 * Lấy (hoặc tạo) một biểu đồ theo id phần tử.
 * Trả null nếu ECharts chưa nạp được, để trang vẫn chạy phần còn lại.
 */
function chartAt(elementId) {
  if (typeof echarts === "undefined") return null;
  if (!charts[elementId]) {
    const el = $(elementId);
    if (!el) return null;
    charts[elementId] = echarts.init(el, null, { renderer: "canvas" });
  }
  return charts[elementId];
}

/* Nền tooltip và lưới dùng chung cho mọi biểu đồ */
const TOOLTIP_BASE = {
  backgroundColor: "rgba(21, 25, 38, 0.96)",
  borderColor: "#2b3245",
  borderWidth: 1,
  textStyle: { color: C.text, fontSize: 12.5 },
  padding: [9, 12],
  extraCssText: "border-radius:10px;box-shadow:0 8px 24px rgba(0,0,0,.45);",
};

const AXIS_LABEL = { color: C.mute, fontSize: 11 };
const SPLIT_LINE = { lineStyle: { color: C.grid, type: "dashed" } };

/* Vẽ lại toàn bộ biểu đồ khi đổi kích thước cửa sổ */
window.addEventListener("resize", () => {
  Object.values(charts).forEach((chart) => chart && chart.resize());
});
