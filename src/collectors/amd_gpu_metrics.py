"""Đọc GPU tích hợp AMD qua sysfs (driver amdgpu).

Vì sao cần: trên laptop hai card chạy chế độ on-demand, GPU RỜI ngủ gần như cả
ngày còn GPU TÍCH HỢP mới là thứ vẽ mọi thứ lên màn hình — kể cả video 4K, vì
nó tự giải mã bằng phần cứng. Chỉ đọc card rời thì dashboard báo "đang nghỉ"
trong khi máy vẫn đang xử lý đồ hoạ, tức là nói sai.

Không cần công cụ ngoài: driver amdgpu phơi hết ra /sys. Máy Intel không có
`gpu_busy_percent` tương đương (phải dùng intel_gpu_top có quyền root) nên
tạm thời chỉ đọc được AMD.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

_DRM_ROOT = Path("/sys/class/drm")
_MB = 1024 * 1024

# Dưới mức này coi như card chỉ đang vẽ giao diện, không thực sự làm việc nặng
_IDLE_BUSY_PCT = 5


def _read_int(path: Path) -> int | None:
    try:
        return int(path.read_text().strip())
    except (OSError, ValueError):
        return None


def _hwmon_value(device: Path, filename: str) -> int | None:
    """Đọc một trường trong thư mục hwmon — tên thư mục có số thứ tự thay đổi."""
    for hwmon in sorted((device / "hwmon").glob("hwmon*")):
        value = _read_int(hwmon / filename)
        if value is not None:
            return value
    return None


def _pci_name(device: Path) -> str:
    """Tên card, viết cho người đọc chứ không phải cho kỹ sư.

    lspci trả "Advanced Micro Devices, Inc. [AMD/ATI] Lucienne (rev c2)" — tên mã
    chip không nói lên điều gì với người dùng. Chỉ giữ lại phần nhận ra được.
    """
    try:
        out = subprocess.run(
            ["lspci", "-s", device.resolve().name],  # slot dạng 0000:05:00.0
            capture_output=True, text=True, timeout=3, check=False,
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return "Card đồ hoạ tích hợp"

    # Bỏ phần đầu "05:00.0 VGA compatible controller: " và đuôi "(rev c2)"
    tail = out.split(": ", 1)[-1] if ": " in out else ""
    tail = re.sub(r"\(rev [^)]*\)", "", tail).strip()

    if "AMD" in tail or "ATI" in tail or "Radeon" in tail:
        return "AMD Radeon"
    if "Intel" in tail:
        return "Intel Graphics"
    return "Card đồ hoạ tích hợp"


def collect() -> list[dict]:
    """Danh sách GPU tích hợp AMD. Rỗng nếu máy không có hoặc không đọc được."""
    gpus: list[dict] = []

    for card in sorted(_DRM_ROOT.glob("card[0-9]*")):
        device = card / "device"
        busy = _read_int(device / "gpu_busy_percent")
        if busy is None:
            continue  # không phải amdgpu, hoặc driver không phơi chỉ số này

        vram_used = _read_int(device / "mem_info_vram_used")
        vram_total = _read_int(device / "mem_info_vram_total")
        temp_milli = _hwmon_value(device, "temp1_input")
        freq_hz = _hwmon_value(device, "freq1_input")

        memory_pct = (
            round(vram_used / vram_total * 100, 1)
            if vram_used is not None and vram_total else 0.0
        )
        idle = busy <= _IDLE_BUSY_PCT

        gpus.append({
            "name": _pci_name(device),
            "kind": "tích hợp",
            "utilization_pct": float(busy),
            "memory_used_mb": round(vram_used / _MB, 1) if vram_used is not None else 0.0,
            "memory_total_mb": round(vram_total / _MB, 1) if vram_total else 0.0,
            "memory_pct": memory_pct,
            # hwmon trả milli-độ và Hz
            "temperature_c": round(temp_milli / 1000, 1) if temp_milli is not None else None,
            "clock_mhz": round(freq_hz / 1_000_000) if freq_hz else None,
            "power_w": None,       # chip tích hợp dùng chung nguồn với CPU, không đo riêng được
            "pstate": None,
            "idle": idle,
            "apps": [],
            "status_text": (
                "đang nhàn, chỉ vẽ giao diện" if idle
                else f"đang xử lý đồ hoạ ở mức {busy}%"
            ),
        })

    return gpus
