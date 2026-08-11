"""Các phép kiểm tra ngưỡng riêng lẻ.

Tách khỏi threshold_engine để mỗi file giữ một trách nhiệm: file này biết cách
đọc từng chỉ số và diễn đạt vấn đề bằng tiếng người; threshold_engine lo việc
tổng hợp thành một kết luận chung.

Mọi câu message ở đây đi thẳng tới người dùng cuối, nên tuyệt đối không dùng
thuật ngữ kỹ thuật.
"""

from __future__ import annotations

from dataclasses import dataclass

from .config import Thresholds

LEVEL_OK = "ok"
LEVEL_WARNING = "warning"
LEVEL_CRITICAL = "critical"

SEVERITY = {LEVEL_OK: 0, LEVEL_WARNING: 1, LEVEL_CRITICAL: 2}


@dataclass
class Finding:
    """Một vấn đề phát hiện được, đã viết sẵn bằng tiếng người."""

    level: str
    metric: str
    message: str
    value: float = 0.0


def grade(value: float, warning: float, critical: float) -> str:
    if value >= critical:
        return LEVEL_CRITICAL
    if value >= warning:
        return LEVEL_WARNING
    return LEVEL_OK


def check_memory(snapshot: dict, t: Thresholds) -> list[Finding]:
    memory = snapshot["memory"]
    percent = memory["percent"]
    level = grade(percent, t.num("memory.warning", 82), t.num("memory.critical", 92))

    # RAM trống tuyệt đối quan trọng hơn %: máy 64GB dùng 85% vẫn còn 9GB thoải mái,
    # máy 8GB dùng 85% thì chỉ còn 1.2GB — mở thêm 1 app là treo.
    if memory["available_mb"] < t.num("memory.min_available_mb", 800):
        level = LEVEL_CRITICAL

    if level == LEVEL_OK:
        return []
    return [
        Finding(level, "memory",
                f"RAM đã dùng {percent:.0f}%, chỉ còn {memory['available_gb']:.1f}GB trống "
                f"trên tổng {memory['total_gb']:.0f}GB.",
                percent)
    ]


def check_cpu(snapshot: dict, t: Thresholds) -> list[Finding]:
    cpu = snapshot["cpu"]
    findings: list[Finding] = []

    level = grade(cpu["percent"], t.num("cpu.warning", 80), t.num("cpu.critical", 92))
    if level != LEVEL_OK:
        findings.append(
            Finding(level, "cpu", f"CPU đang chạy ở {cpu['percent']:.0f}% công suất.",
                    cpu["percent"])
        )

    # Hàng đợi bắt được cả tiến trình đang chờ ổ đĩa — CPU 30% mà hàng đợi dài
    # nghĩa là máy nghẽn đọc ghi, người dùng vẫn thấy giật.
    load_level = grade(cpu["load_ratio"], t.num("load.warning", 1.2), t.num("load.critical", 2.0))
    if load_level != LEVEL_OK:
        findings.append(
            Finding(load_level, "load",
                    f"Máy đang phải xử lý nhiều việc hơn khả năng: hàng đợi gấp "
                    f"{cpu['load_ratio']:.1f} lần số nhân CPU ({cpu['core_count']} nhân).",
                    cpu["load_ratio"])
        )
    return findings


def check_swap(snapshot: dict, t: Thresholds) -> list[Finding]:
    swap = snapshot["swap"]
    if swap["total_gb"] <= 0:
        return []

    level = grade(swap["percent"], t.num("swap.warning", 25), t.num("swap.critical", 60))
    if level == LEVEL_OK:
        return []
    return [
        Finding(level, "swap",
                f"Máy đang phải mượn {swap['used_gb']:.1f}GB từ ổ cứng làm bộ nhớ tạm "
                f"— đây là lý do máy chậm hẳn đi.",
                swap["percent"])
    ]


def check_disks(snapshot: dict, t: Thresholds) -> list[Finding]:
    findings: list[Finding] = []
    watched = t.get("disk.mounts") or []

    for disk in snapshot.get("disks", []):
        if watched and disk["mount"] not in watched:
            continue
        level = grade(disk["percent"], t.num("disk.warning", 85), t.num("disk.critical", 93))
        if level == LEVEL_OK:
            continue
        findings.append(
            Finding(level, "disk",
                    f"Ổ {disk['mount']} đã dùng {disk['percent']:.0f}%, "
                    f"chỉ còn {disk['free_gb']:.0f}GB trống.",
                    disk["percent"])
        )
    return findings


def check_temperature(snapshot: dict, t: Thresholds) -> list[Finding]:
    temp = snapshot.get("temperature")
    if not temp:
        return []

    current = temp["current_c"]
    level = grade(current, t.num("temperature.warning", 80), t.num("temperature.critical", 90))
    if level == LEVEL_OK:
        return []
    return [
        Finding(level, "temperature",
                f"CPU đang nóng {current:.0f}°C — máy sẽ tự giảm tốc để hạ nhiệt.", current)
    ]


def check_gpus(snapshot: dict, t: Thresholds) -> list[Finding]:
    findings: list[Finding] = []
    for gpu in snapshot.get("gpus") or []:
        # Card đang ngủ (laptop Optimus) thì mọi chỉ số đều đáy — không có gì để báo
        if gpu.get("idle"):
            continue

        # Card tích hợp mượn RAM hệ thống làm bộ nhớ đồ hoạ, phần này đầy là
        # chuyện thường ngày và không nói lên điều gì — RAM đã có mục riêng rồi.
        mem_level = LEVEL_OK if gpu.get("kind") == "tích hợp" else grade(
            gpu["memory_pct"], t.num("gpu.memory_warning", 85),
            t.num("gpu.memory_critical", 95),
        )
        if mem_level != LEVEL_OK:
            findings.append(
                Finding(mem_level, "gpu_memory",
                        f"Bộ nhớ card đồ hoạ {gpu['name']} đã dùng {gpu['memory_pct']:.0f}%.",
                        gpu["memory_pct"])
            )

        # Driver laptop hay trả '[N/A]' cho nhiệt độ khi card vừa thức dậy
        temp = gpu.get("temperature_c")
        if temp is None:
            continue
        temp_level = grade(temp, t.num("gpu.temp_warning", 80), t.num("gpu.temp_critical", 88))
        if temp_level != LEVEL_OK:
            findings.append(
                Finding(temp_level, "gpu_temp", f"Card đồ hoạ đang nóng {temp:.0f}°C.", temp)
            )
    return findings


def check_hogs(snapshot: dict, t: Thresholds) -> list[Finding]:
    """App nào một mình ngốn quá nhiều thì gọi đích danh."""
    findings: list[Finding] = []
    mem_limit = t.num("process.hog_memory_pct", 25)
    cpu_limit = t.num("process.hog_cpu_pct", 70)

    for app in snapshot.get("top_apps", []):
        if app["memory_pct"] >= mem_limit:
            findings.append(
                Finding(LEVEL_WARNING, "process_memory",
                        f"{app['name']} một mình đang giữ {app['memory_pct']:.0f}% RAM "
                        f"({app['memory_mb'] / 1024:.1f}GB).",
                        app["memory_pct"])
            )
        if app["cpu_percent"] >= cpu_limit:
            findings.append(
                Finding(LEVEL_WARNING, "process_cpu",
                        f"{app['name']} đang chiếm {app['cpu_percent']:.0f}% CPU toàn máy.",
                        app["cpu_percent"])
            )
    return findings


# Chạy theo đúng thứ tự này; RAM đứng đầu vì đó là thứ hay gây treo máy nhất
ALL_CHECKS = (
    check_memory,
    check_cpu,
    check_swap,
    check_disks,
    check_temperature,
    check_gpus,
    check_hogs,
)
