/* Vòng nạp dữ liệu của dashboard.
   Các hàm vẽ (render-status, render-details, charts-timeline, charts-breakdown)
   nằm ở những file được nạp trước file này. */

const REFRESH_MS = (Number(document.body.dataset.refresh) || 5) * 1000;
// Biểu đồ lịch sử đổi chậm hơn nhiều so với số liệu tức thời nên nạp thưa hơn
const SLOW_REFRESH_MS = 30000;

// Khoảng thời gian đang xem trên biểu đồ diễn biến
let rangeMinutes = 60;

/* Số liệu tức thời — chạy mỗi vài giây. */
async function refresh() {
  const badge = $("daemon-badge");
  try {
    const state = await (await fetch("/api/state")).json();
    if (!state.snapshot || !state.snapshot.memory) return;

    renderVerdict(state);
    renderSignals(state.assessment || {});
    renderGauges(state.snapshot);
    renderApps(state.snapshot);

    // Hai biểu đồ này vẽ từ ảnh chụp hiện tại nên cập nhật cùng nhịp
    renderMemorySplit(state.snapshot);
    renderCores(state.snapshot);
    renderDisks(state.snapshot);

    $("updated-at").textContent = fmtTime(state.updated_at);
    badge.textContent = state.daemon_running ? "đang theo dõi" : "daemon chưa chạy";
    badge.className = `badge ${state.daemon_running ? "badge-live" : "badge-stale"}`;
  } catch (err) {
    badge.textContent = "mất kết nối";
    badge.className = "badge badge-stale";
  }
}

/* Biểu đồ lịch sử — hỏng thì bỏ qua, đừng chặn phần chính. */
async function refreshHistory() {
  try {
    const [history, appTrend] = await Promise.all([
      (await fetch(`/api/history?minutes=${rangeMinutes}`)).json(),
      (await fetch(`/api/app-history?minutes=${rangeMinutes}&top=5`)).json(),
    ]);
    renderTimeline(history.points || []);
    renderAppTrend(appTrend.series || []);
  } catch (err) {
    /* im lặng bỏ qua */
  }
}

/* Chọn khoảng thời gian: 15 phút / 1 giờ / 6 giờ / 24 giờ */
$("range-tabs").addEventListener("click", (event) => {
  const tab = event.target.closest(".range-tab");
  if (!tab) return;

  rangeMinutes = Number(tab.dataset.minutes);
  $("range-tabs").querySelectorAll(".range-tab")
    .forEach((el) => el.classList.toggle("active", el === tab));
  refreshHistory();
});

$("analyze-btn").addEventListener("click", async (event) => {
  const btn = event.currentTarget;
  btn.disabled = true;
  btn.textContent = "Đang hỏi Claude…";
  try {
    const resp = await fetch("/api/analyze", { method: "POST" });
    if (!resp.ok) {
      const err = await resp.json();
      alert(err.error || "Không phân tích được.");
    }
    await refresh();
  } finally {
    btn.disabled = false;
    btn.textContent = "Phân tích ngay";
  }
});

refresh();
refreshHistory();
setInterval(refresh, REFRESH_MS);
setInterval(refreshHistory, SLOW_REFRESH_MS);
