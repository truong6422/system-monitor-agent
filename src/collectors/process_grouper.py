"""Gộp tiến trình theo ứng dụng.

htop hiện 60 dòng `chrome --type=renderer`; ở đây chỉ có 1 dòng "Google Chrome 9.2GB".
Đó là điểm khác biệt lớn nhất về khả năng đọc hiểu.

Lưu ý về cpu_percent: psutil tính % CPU dựa trên khoảng cách giữa 2 lần gọi.
Lần gọi đầu tiên luôn trả 0.0 nên cần "mồi" (prime) trước — daemon giữ tiến trình
sống giữa các vòng lặp nên từ vòng thứ 2 số liệu mới chuẩn.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import psutil

from .friendly_names import AppIdentity, identify

# Các trường lấy 1 lần cho mọi tiến trình — gọi as_dict hàng loạt nhanh hơn nhiều
# so với truy cập từng thuộc tính (mỗi lần đọc thuộc tính là 1 lần đọc /proc).
_FIELDS = ("pid", "name", "memory_info", "cpu_percent", "cmdline", "username")

_MB = 1024 * 1024


@dataclass
class AppUsage:
    """Mức tiêu thụ tài nguyên của một ứng dụng (đã gộp mọi tiến trình con)."""

    identity: AppIdentity
    memory_mb: float = 0.0
    cpu_percent: float = 0.0
    process_count: int = 0
    pids: list[int] = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.identity.name

    def to_dict(self, total_memory_mb: float) -> dict:
        return {
            "name": self.identity.name,
            "role": self.identity.role,
            "icon": self.identity.icon,
            "is_system": self.identity.is_system,
            "memory_mb": round(self.memory_mb, 1),
            "memory_pct": round(self.memory_mb / total_memory_mb * 100, 1)
            if total_memory_mb
            else 0.0,
            "cpu_percent": round(self.cpu_percent, 1),
            "process_count": self.process_count,
            # Chỉ giữ vài pid đầu — dashboard không cần cả 60 cái
            "sample_pids": self.pids[:5],
        }


def prime_cpu_counters() -> None:
    """Mồi bộ đếm CPU của psutil. Gọi 1 lần lúc khởi động daemon.

    Không mồi thì lần đo đầu tiên mọi tiến trình đều báo 0% CPU.
    """
    for proc in psutil.process_iter(["pid"]):
        try:
            proc.cpu_percent(interval=None)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue


def collect_apps(cpu_core_count: int) -> list[AppUsage]:
    """Duyệt toàn bộ tiến trình, gộp theo tên ứng dụng.

    cpu_core_count dùng để quy đổi: psutil trả 800% khi 1 app chiếm trọn 8 nhân,
    người dùng cần thấy "67% toàn máy" chứ không phải "800%".
    """
    grouped: dict[str, AppUsage] = {}

    for proc in psutil.process_iter(_FIELDS):
        try:
            info = proc.info
            # Tiến trình có thể chết ngay giữa lúc đang duyệt — bỏ qua, không nổ
            memory = info.get("memory_info")
            if memory is None:
                continue

            cmdline = " ".join(info.get("cmdline") or [])
            identity = identify(info.get("name") or "", cmdline)

            usage = grouped.get(identity.name)
            if usage is None:
                usage = AppUsage(identity=identity)
                grouped[identity.name] = usage

            # RSS = RAM vật lý thực sự đang chiếm. Các tiến trình Chrome dùng chung
            # bộ nhớ nên cộng RSS sẽ hơi thừa, nhưng đây là cách htop/top cũng làm
            # và sai số chấp nhận được so với việc tính USS (rất chậm).
            usage.memory_mb += memory.rss / _MB
            usage.cpu_percent += (info.get("cpu_percent") or 0.0) / max(cpu_core_count, 1)
            usage.process_count += 1
            usage.pids.append(info.get("pid", 0))
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue

    return list(grouped.values())


def top_apps(apps: list[AppUsage], limit: int, min_memory_mb: float) -> list[AppUsage]:
    """Sắp theo mức ngốn tài nguyên. Ưu tiên app của người dùng hơn app hệ thống.

    Điểm xếp hạng: RAM là chính (đơn vị MB), CPU nhân 50 để 1% CPU ~ 50MB RAM
    về mức "đáng chú ý" — nếu không, app ăn 100% CPU nhưng ít RAM sẽ không bao giờ
    lọt vào bảng, đúng lúc nó là thủ phạm làm máy giật.
    """

    def score(app: AppUsage) -> float:
        weight = 0.6 if app.identity.is_system else 1.0
        return (app.memory_mb + app.cpu_percent * 50) * weight

    candidates = [
        app for app in apps if app.memory_mb >= min_memory_mb or app.cpu_percent >= 5.0
    ]
    return sorted(candidates, key=score, reverse=True)[:limit]
