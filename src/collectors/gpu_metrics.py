"""Đọc thông số GPU NVIDIA qua nvidia-smi.

Máy không có GPU rời, driver hỏng, hoặc nvidia-smi treo -> trả None.
Không bao giờ để chuyện GPU làm chết vòng lặp giám sát.

Lưu ý về laptop Optimus (prime-select on-demand): card rời NGỦ hoàn toàn cho tới
khi có app yêu cầu đích danh. Lúc đó 0% là số liệu đúng, không phải lỗi đọc —
nên phải nói rõ "đang nghỉ" thay vì hiện 0% trơ ra như thể hỏng.
"""

from __future__ import annotations

import shutil
import subprocess

_QUERY = ",".join([
    "name",
    "utilization.gpu",
    "memory.used",
    "memory.total",
    "temperature.gpu",
    "power.draw",       # W — phân biệt ngủ (~1W) với đang chạy (hàng chục W)
    "clocks.sm",        # MHz — xung nhân, tụt sâu khi ngủ
    "pstate",           # P0 = full tốc, P8 = ngủ sâu nhất
])
_TIMEOUT_SECONDS = 5
_PMON_TIMEOUT_SECONDS = 8  # pmon lấy mẫu ~1 giây nên cần rộng tay hơn

# Ngưỡng coi là "đang nghỉ". Nhiệt độ KHÔNG nằm trong danh sách này: trên laptop,
# card rời dùng chung khối tản nhiệt với CPU nên vẫn 50°C dù đang ngủ hoàn toàn.
# Điện năng và xung nhân mới là thứ phân biệt được ngủ với chạy.
_IDLE_CLOCK_MHZ = 500
_IDLE_UTIL_PCT = 5
_IDLE_POWER_W = 8


def available() -> bool:
    return shutil.which("nvidia-smi") is not None


def _run(args: list[str]) -> str | None:
    try:
        proc = subprocess.run(
            ["nvidia-smi", *args, "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=_TIMEOUT_SECONDS, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return proc.stdout if proc.returncode == 0 else None


def _gpu_processes() -> list[dict]:
    """Mọi tiến trình đang dùng GPU, cả đồ hoạ (type G) lẫn tính toán (type C).

    `--query-compute-apps` CHỈ trả về type C, nên nếu dùng nó thì một ván game
    hay Blender đang render qua card rời sẽ không hiện ra. `pmon` thấy cả hai.

    pmon lấy mẫu trong ~1 giây nên chỉ gọi khi card đã có dấu hiệu hoạt động,
    không gọi ở mỗi vòng lặp.
    """
    try:
        proc = subprocess.run(
            ["nvidia-smi", "pmon", "-c", "1"],
            capture_output=True, text=True, timeout=_PMON_TIMEOUT_SECONDS, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if proc.returncode != 0:
        return []

    apps = []
    for line in proc.stdout.splitlines():
        if line.startswith("#") or not line.strip():
            continue
        # Cột: gpu pid type sm mem enc dec [jpg ofa] command
        parts = line.split()
        if len(parts) < 4:
            continue
        try:
            pid = int(parts[1])
        except ValueError:
            continue

        sm = parts[3]
        apps.append({
            "pid": pid,
            "name": parts[-1],
            "kind": "đồ hoạ" if parts[2] == "G" else "tính toán",
            # pmon trả "-" khi tiến trình có mở GPU nhưng không dùng chu kỳ nào
            "sm_pct": float(sm) if sm.replace(".", "", 1).isdigit() else 0.0,
        })
    return apps


def collect() -> list[dict] | None:
    """Trả danh sách GPU, hoặc None nếu không đọc được.

    None và [] khác nhau: None = không có/không đọc được, [] = có công cụ
    nhưng không thấy GPU nào.
    """
    if not available():
        return None

    out = _run([f"--query-gpu={_QUERY}"])
    if out is None:
        return None

    gpus: list[dict] = []
    for line in out.strip().splitlines():
        parsed = _parse_line(line)
        if parsed:
            gpus.append(parsed)

    # Chỉ tra danh sách tiến trình khi card đã thức — pmon tốn ~1 giây, không
    # đáng chạy mỗi vòng lặp chỉ để nhận về "card vẫn đang ngủ".
    if any(not gpu["idle"] for gpu in gpus):
        apps = _gpu_processes()
        for gpu in gpus:
            gpu["apps"] = apps
            gpu["status_text"] = _status_text(gpu["idle"], apps, gpu["utilization_pct"])
    return gpus


def _to_float(raw: str) -> float | None:
    """Driver trả '[N/A]' cho trường không hỗ trợ (hay gặp trên laptop)."""
    try:
        return float(raw)
    except ValueError:
        return None


def _parse_line(line: str) -> dict | None:
    parts = [part.strip() for part in line.split(",")]
    if len(parts) < 8:
        return None

    name = parts[0]
    util = _to_float(parts[1])
    mem_used = _to_float(parts[2])
    mem_total = _to_float(parts[3])
    temp = _to_float(parts[4])
    power = _to_float(parts[5])
    clock = _to_float(parts[6])
    pstate = parts[7]

    # Thiếu 3 số cốt lõi thì dòng này vô nghĩa
    if util is None or mem_used is None or mem_total is None:
        return None

    # Xét theo chỉ số phần cứng, KHÔNG theo danh sách tiến trình: Xorg gần như
    # luôn có mặt trên GPU mà chẳng dùng chu kỳ nào, nên "có tiến trình" không
    # đồng nghĩa với "đang làm việc". Xung nhân và điện năng mới là bằng chứng thật.
    idle = (
        util <= _IDLE_UTIL_PCT
        and (clock is None or clock <= _IDLE_CLOCK_MHZ)
        and (power is None or power <= _IDLE_POWER_W)
    )

    return {
        "name": name,
        "utilization_pct": round(util, 1),
        "memory_used_mb": round(mem_used, 1),
        "memory_total_mb": round(mem_total, 1),
        "memory_pct": round(mem_used / mem_total * 100, 1) if mem_total else 0.0,
        "temperature_c": round(temp, 1) if temp is not None else None,
        "power_w": round(power, 1) if power is not None else None,
        "clock_mhz": round(clock) if clock is not None else None,
        "pstate": pstate,
        "idle": idle,
        "apps": [],
        "status_text": _status_text(idle, [], util),
    }


def _status_text(idle: bool, apps: list[dict], util: float) -> str:
    """Một câu tiếng người mô tả card đang làm gì."""
    if idle:
        return "đang ngủ, chưa app nào cần tới card rời"

    # Chỉ kể tên app thực sự đang dùng chu kỳ GPU; Xorg mở sẵn nhưng 0% thì kể ra
    # chỉ gây hiểu nhầm là nó đang ngốn card.
    busy = [app["name"] for app in apps if app["sm_pct"] > 0]
    if busy:
        return f"đang chạy cho {', '.join(busy[:3])}"
    return f"đang hoạt động ở mức {util:.0f}%"
