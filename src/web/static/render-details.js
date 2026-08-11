/* Phần dưới dashboard: bảng ứng dụng, biểu đồ 60 phút, lịch sử cảnh báo.
   Phần tra cứu — xem khi đã biết máy đang có vấn đề. */

/* ---------- Danh sách ứng dụng ---------- */
function renderApps(snapshot) {
  const box = $("apps");
  box.innerHTML = "";
  $("process-total").textContent = `${snapshot.process_total} tiến trình đang chạy`;

  (snapshot.top_apps || []).forEach((app) => {
    const row = document.createElement("div");
    row.className = "app-row";

    const icon = document.createElement("div");
    icon.className = "app-icon";
    icon.textContent = app.icon;

    const info = document.createElement("div");
    const name = document.createElement("div");
    name.className = "app-name";
    name.textContent = app.name;
    if (app.process_count > 1) {
      const count = document.createElement("span");
      count.className = "muted";
      count.textContent = `  ${app.process_count} tiến trình`;
      name.append(count);
    }
    const role = document.createElement("div");
    role.className = "app-role";
    role.textContent = app.role;
    const bar = document.createElement("div");
    bar.className = "app-bar";
    bar.style.width = `${Math.min(app.memory_pct * 2, 100)}%`;
    info.append(name, role, bar);

    const mem = document.createElement("div");
    mem.className = "app-metric";
    mem.innerHTML = "<small></small>";
    mem.prepend(document.createTextNode(`${(app.memory_mb / 1024).toFixed(1)}GB`));
    mem.querySelector("small").textContent = `${app.memory_pct.toFixed(0)}% RAM`;

    const cpu = document.createElement("div");
    cpu.className = "app-metric app-cpu";
    cpu.innerHTML = "<small>CPU</small>";
    cpu.prepend(document.createTextNode(`${app.cpu_percent.toFixed(0)}%`));

    row.append(icon, info, mem, cpu);
    box.append(row);
  });
}
