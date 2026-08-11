/* Phần trên dashboard: kết luận của Claude, tín hiệu dự báo, các đồng hồ đo.
   Đây là thứ người dùng nhìn trong 2 giây đầu. */

/* ---------- Khối kết luận: thứ người dùng đọc đầu tiên ---------- */
function renderVerdict(state) {
  const assessment = state.assessment || {};
  const analysis = state.analysis || {};
  const level = assessment.level || "ok";

  $("verdict").className = `verdict verdict-${level}`;
  $("verdict-icon").textContent = LEVEL_ICON[level] || "•";
  $("verdict-label").textContent = assessment.label || LEVEL_TEXT[level] || "";

  // Ưu tiên câu của Claude; chưa có thì ghép từ các phát hiện của tầng ngưỡng
  const findings = assessment.findings || [];
  $("verdict-headline").textContent =
    analysis.headline || (findings[0] && findings[0].message) || "Máy đang chạy bình thường";
  $("verdict-explanation").textContent =
    analysis.explanation || findings.map((f) => f.message).join(" ") || "";

  const adviceList = $("verdict-advice");
  adviceList.innerHTML = "";
  const advice = analysis.advice || [];
  adviceList.classList.toggle("hidden", advice.length === 0);
  advice.forEach((tip) => {
    const li = document.createElement("li");
    li.append(document.createTextNode(tip));
    adviceList.append(li);
  });

  const meta = [];
  if (state.analysed_at) meta.push(`Claude phân tích lúc ${fmtTime(state.analysed_at)}`);
  if (analysis.source === "fallback") meta.push("(Claude không phản hồi — dùng bản mô tả rút gọn)");
  $("verdict-meta").textContent = meta.join(" ");
  $("analysis-source").textContent = analysis.source ? `nguồn: ${analysis.source}` : "";
}

/* ---------- Dự báo & bất thường ---------- */
function renderSignals(assessment) {
  const box = $("signals");
  box.innerHTML = "";
  const predictions = assessment.predictions || [];
  const anomalies = assessment.anomalies || [];
  box.classList.toggle("hidden", predictions.length + anomalies.length === 0);

  const add = (text, cls, icon) => {
    const div = document.createElement("div");
    div.className = `signal ${cls}`;
    const iconEl = document.createElement("span");
    iconEl.textContent = icon;
    const body = document.createElement("span");
    body.textContent = text;
    div.append(iconEl, body);
    box.append(div);
  };
  predictions.forEach((t) => add(t, "signal-predict", "🔮"));
  anomalies.forEach((t) => add(t, "signal-anomaly", "📈"));
}

/* ---------- Đồng hồ đo ---------- */
function gauge(name, value, note, level, unit = "%") {
  const el = document.createElement("div");
  el.className = "gauge";
  el.innerHTML = `
    <div class="gauge-head">
      <span class="gauge-name"></span>
      <span class="gauge-value"></span>
    </div>
    <div class="gauge-track"><div class="gauge-fill fill-${level}"></div></div>
    <p class="gauge-note"></p>`;
  el.querySelector(".gauge-name").textContent = name;
  el.querySelector(".gauge-value").textContent = `${value.toFixed(0)}${unit}`;
  // Thanh đo luôn theo thang 0-100; với nhiệt độ thì 100°C là mốc tối đa hợp lý
  el.querySelector(".gauge-fill").style.width = `${Math.min(value, 100)}%`;
  el.querySelector(".gauge-note").textContent = note;
  return el;
}

/* Ô chỉ số dạng chữ, cho trạng thái không quy ra phần trăm được ("Đang nghỉ"). */
function gaugeText(name, valueText, note) {
  const el = document.createElement("div");
  el.className = "gauge";
  el.innerHTML = `
    <div class="gauge-head">
      <span class="gauge-name"></span>
      <span class="gauge-value gauge-value-text"></span>
    </div>
    <div class="gauge-track"><div class="gauge-fill fill-idle" style="width:100%"></div></div>
    <p class="gauge-note"></p>`;
  el.querySelector(".gauge-name").textContent = name;
  el.querySelector(".gauge-value").textContent = valueText;
  el.querySelector(".gauge-note").textContent = note;
  return el;
}

function renderGauges(snapshot) {
  const box = $("gauges");
  box.innerHTML = "";
  const { memory, cpu, swap } = snapshot;

  box.append(gauge("Bộ nhớ RAM", memory.percent,
    `còn ${memory.available_gb.toFixed(1)}GB trống trên ${memory.total_gb.toFixed(0)}GB`,
    levelOf(memory.percent, 82, 92)));

  box.append(gauge("Bộ xử lý CPU", cpu.percent,
    `${cpu.core_count} nhân · hàng đợi gấp ${cpu.load_ratio} lần`,
    levelOf(cpu.percent, 80, 92)));

  if (swap.total_gb > 0) {
    box.append(gauge("Mượn từ ổ cứng", swap.percent,
      swap.percent > 25
        ? `${swap.used_gb.toFixed(1)}GB — đây là lý do máy chậm`
        : `${swap.used_gb.toFixed(1)}GB, chưa đáng ngại`,
      levelOf(swap.percent, 25, 60)));
  }

  (snapshot.disks || []).forEach((disk) => {
    box.append(gauge(`Ổ ${disk.mount}`, disk.percent,
      `còn ${disk.free_gb.toFixed(0)}GB trống`, levelOf(disk.percent, 85, 93)));
  });

  if (snapshot.temperature) {
    const t = snapshot.temperature.current_c;
    const note = t >= 80 ? "đang nóng, máy sẽ tự giảm tốc" : "trong mức an toàn";
    box.append(gauge("Nhiệt độ CPU", t, note, levelOf(t, 80, 90), "°C"));
  }

  (snapshot.gpus || []).forEach((gpu) => {
    // Máy hai card: phải nói rõ đang xem card nào, nếu không người dùng thấy
    // "Card đồ hoạ: đang nghỉ" lại tưởng máy không xử lý được đồ hoạ.
    const label = gpu.kind === "tích hợp" ? "Card tích hợp" : "Card rời";

    const bits = [gpu.name];
    if (gpu.temperature_c != null) bits.push(`${gpu.temperature_c.toFixed(0)}°C`);
    if (gpu.power_w != null) bits.push(`${gpu.power_w.toFixed(1)}W`);
    const note = `${gpu.status_text || ""} · ${bits.join(" · ")}`;

    // Card ngủ: hiện chữ thay vì "0%" — số 0 trơ ra nhìn như hỏng, trong khi
    // đây là trạng thái đúng và tốt (card rời ngủ nghĩa là máy đang tiết kiệm pin).
    if (gpu.idle) {
      box.append(gaugeText(label, gpu.kind === "tích hợp" ? "Nhàn" : "Đang nghỉ", note));
      return;
    }
    box.append(gauge(label, gpu.utilization_pct, note,
      levelOf(gpu.utilization_pct, 85, 95)));
  });
}
