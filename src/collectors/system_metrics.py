"""Chụp một "bức ảnh" tình trạng máy tại thời điểm hiện tại.

Toàn bộ số liệu đọc từ /proc qua psutil — rất rẻ, chạy mỗi 5 giây không đáng kể.
Mọi phép đo phụ (nhiệt độ, GPU, pin) đều được bọc lỗi: thiếu cảm biến là chuyện
bình thường trên máy ảo/máy để bàn, không được làm chết vòng lặp.
"""

from __future__ import annotations

import time
from datetime import datetime

import psutil

from . import amd_gpu_metrics, gpu_metrics, process_grouper

_MB = 1024 * 1024
_GB = 1024 * 1024 * 1024

# Bỏ qua các "ổ đĩa" ảo — chúng luôn đầy 100% và không nói lên điều gì
_PSEUDO_FILESYSTEMS = {"squashfs", "tmpfs", "devtmpfs", "overlay", "ramfs", "efivarfs"}

# Phân vùng nhỏ hơn ngần này không đáng theo dõi (/boot/efi, /boot)
_MIN_DISK_SIZE_GB = 5


def cpu_core_count() -> int:
    return psutil.cpu_count(logical=True) or 1


def collect(top_n: int = 8, min_memory_mb: float = 50.0) -> dict:
    """Chụp toàn cảnh hệ thống. Trả dict sẵn sàng ghi JSON."""
    cores = cpu_core_count()
    memory = psutil.virtual_memory()
    swap = psutil.swap_memory()

    apps = process_grouper.collect_apps(cores)
    total_memory_mb = memory.total / _MB
    top = process_grouper.top_apps(apps, top_n, min_memory_mb)

    return {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "cpu": _cpu_section(cores),
        "memory": {
            "total_gb": round(memory.total / _GB, 2),
            "used_gb": round((memory.total - memory.available) / _GB, 2),
            "available_gb": round(memory.available / _GB, 2),
            "available_mb": round(memory.available / _MB, 1),
            "percent": round(memory.percent, 1),
        },
        "swap": {
            "total_gb": round(swap.total / _GB, 2),
            "used_gb": round(swap.used / _GB, 2),
            "percent": round(swap.percent, 1),
        },
        "disks": _disk_section(),
        "network": _network_section(),
        "temperature": _temperature_section(),
        "gpus": _all_gpus(),
        "battery": _battery_section(),
        "uptime_hours": _uptime_hours(),
        "process_total": len(psutil.pids()),
        "top_apps": [app.to_dict(total_memory_mb) for app in top],
    }


def _all_gpus() -> list[dict] | None:
    """Gộp mọi card đồ hoạ: rời (NVIDIA) và tích hợp (AMD).

    Trên laptop hai card, card rời ngủ gần như cả ngày còn card tích hợp mới là
    thứ đang vẽ màn hình. Chỉ hiện card rời thì dashboard báo "đang nghỉ" trong
    khi máy vẫn đang xử lý đồ hoạ.
    """
    gpus: list[dict] = []

    discrete = gpu_metrics.collect()
    if discrete:
        for gpu in discrete:
            gpu.setdefault("kind", "rời")
        gpus += discrete

    gpus += amd_gpu_metrics.collect()
    return gpus or None


def _cpu_section(cores: int) -> dict:
    """interval=None = không chặn luồng; lấy chênh lệch so với lần gọi trước."""
    load_1, load_5, load_15 = psutil.getloadavg()
    return {
        "percent": round(psutil.cpu_percent(interval=None), 1),
        "per_core": [round(value, 1) for value in psutil.cpu_percent(interval=None, percpu=True)],
        "core_count": cores,
        "load_1m": round(load_1, 2),
        "load_5m": round(load_5, 2),
        "load_15m": round(load_15, 2),
        # Load chia số nhân: >1.0 nghĩa là hàng đợi dài hơn năng lực xử lý
        "load_ratio": round(load_1 / cores, 2) if cores else 0.0,
    }


def _disk_section() -> list[dict]:
    """Chỉ lấy ổ thật. Ổ ảo (snap, tmpfs) luôn 100% nên báo động là báo động giả."""
    disks: list[dict] = []
    for part in psutil.disk_partitions(all=False):
        if part.fstype.lower() in _PSEUDO_FILESYSTEMS:
            continue
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except (PermissionError, OSError):
            # Ổ mạng bị ngắt kết nối sẽ ném lỗi ở đây
            continue

        # Bỏ qua phân vùng tí hon như /boot/efi (~100MB): chúng đầy dần là chuyện
        # bình thường và hiển thị "còn 0GB" chỉ làm người dùng hoảng vô cớ.
        if usage.total < _MIN_DISK_SIZE_GB * _GB:
            continue
        disks.append(
            {
                "mount": part.mountpoint,
                "device": part.device,
                "fstype": part.fstype,
                "total_gb": round(usage.total / _GB, 1),
                "used_gb": round(usage.used / _GB, 1),
                "free_gb": round(usage.free / _GB, 1),
                "percent": round(usage.percent, 1),
            }
        )
    return disks


def _network_section() -> dict:
    """Tổng byte đã truyền. Tốc độ thực do tầng trên tính từ 2 mẫu liên tiếp."""
    counters = psutil.net_io_counters()
    return {
        "bytes_sent": counters.bytes_sent,
        "bytes_recv": counters.bytes_recv,
        "monotonic": time.monotonic(),  # dùng monotonic để tính tốc độ, không lệch khi đổi giờ
    }


def _temperature_section() -> dict | None:
    """Nhiệt độ CPU. Máy ảo và nhiều máy để bàn không có cảm biến -> None."""
    try:
        readings = psutil.sensors_temperatures()
    except (AttributeError, OSError):
        return None
    if not readings:
        return None

    # Ưu tiên cảm biến CPU thật; tên khác nhau tuỳ hãng chip
    for key in ("coretemp", "k10temp", "zenpower", "cpu_thermal", "acpitz"):
        entries = readings.get(key)
        if not entries:
            continue
        temps = [entry.current for entry in entries if entry.current]
        if temps:
            return {"source": key, "current_c": round(max(temps), 1)}

    # Không nhận ra tên cảm biến nào -> lấy giá trị cao nhất đọc được
    all_temps = [
        entry.current for entries in readings.values() for entry in entries if entry.current
    ]
    if not all_temps:
        return None
    return {"source": "auto", "current_c": round(max(all_temps), 1)}


def _battery_section() -> dict | None:
    try:
        battery = psutil.sensors_battery()
    except (AttributeError, OSError):
        return None
    if battery is None:
        return None
    return {
        "percent": round(battery.percent, 1),
        "plugged_in": bool(battery.power_plugged),
    }


def _uptime_hours() -> float:
    return round((time.time() - psutil.boot_time()) / 3600, 1)


def network_speed(previous: dict | None, current: dict) -> dict:
    """Tốc độ mạng MB/s tính từ 2 mẫu liên tiếp. Mẫu đầu tiên trả 0."""
    if not previous:
        return {"sent_mbps": 0.0, "recv_mbps": 0.0}

    elapsed = current["monotonic"] - previous.get("monotonic", current["monotonic"])
    if elapsed <= 0:
        return {"sent_mbps": 0.0, "recv_mbps": 0.0}

    return {
        "sent_mbps": round((current["bytes_sent"] - previous["bytes_sent"]) / _MB / elapsed, 2),
        "recv_mbps": round((current["bytes_recv"] - previous["bytes_recv"]) / _MB / elapsed, 2),
    }
