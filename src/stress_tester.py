"""Tạo tải giả để thử toàn bộ chuỗi cảnh báo trên máy thật.

Vì sao cần: cách duy nhất để biết chắc cảnh báo có chạy không là làm máy căng
thật rồi xem thông báo có tới Teams không. Ngồi đợi máy tự quá tải thì có khi
cả tuần mới gặp, mà lúc gặp lại đang bận việc khác.

An toàn:
- Luôn chừa lại một khoảng RAM cho hệ thống, không bao giờ nhắm tới 100%.
- Có thời hạn cứng, hết giờ tự thả.
- Ctrl+C là thả ngay lập tức.
- Cấp phát theo từng khối nhỏ và dừng nếu RAM trống tụt dưới mức an toàn.
"""

from __future__ import annotations

import multiprocessing
import time
from dataclasses import dataclass

import psutil

_MB = 1024 * 1024
# Cấp phát từng khối 64MB: đủ nhỏ để dừng kịp, đủ lớn để không chậm
_CHUNK_MB = 64
# Không bao giờ để RAM trống tụt dưới mức này, kể cả khi nhắm mức "quá tải".
# Dưới ngưỡng này Linux bắt đầu kill tiến trình bừa bãi.
_SAFETY_FLOOR_MB = 700


@dataclass
class StressPlan:
    """Mức tải cần tạo."""

    target_memory_pct: float   # tổng % RAM muốn máy đạt tới
    cpu_workers: int           # số tiến trình quay CPU
    duration_seconds: int


def plan_for(level: str, duration: int, cpu_cores: int) -> StressPlan:
    """Dựng kế hoạch tải để chạm đúng mức cảnh báo muốn thử."""
    memory = psutil.virtual_memory()
    current_pct = memory.percent

    if level == "critical":
        # Vượt ngưỡng critical (92%) một chút cho chắc
        target = 94.0
        workers = max(cpu_cores, 1)
    else:
        # Vượt ngưỡng warning (82%) nhưng chưa tới critical
        target = 86.0
        workers = max(cpu_cores // 2, 1)

    # Máy đã căng sẵn thì đừng đẩy thêm nữa
    target = max(target, current_pct)
    return StressPlan(target_memory_pct=target, cpu_workers=workers, duration_seconds=duration)


def _spin_cpu(stop_at: float) -> None:
    """Quay vòng vô nghĩa để đốt CPU tới thời điểm hẹn."""
    while time.time() < stop_at:
        # Phép tính đủ nặng để chiếm trọn một nhân, không gọi hàm hệ thống
        sum(i * i for i in range(20000))


def _grab_memory(target_pct: float, blocks: list[bytearray]) -> str | None:
    """Cấp phát thêm RAM cho tới khi chạm mục tiêu. Trả lý do nếu phải dừng sớm."""
    while True:
        memory = psutil.virtual_memory()
        if memory.percent >= target_pct:
            return None
        if memory.available / _MB <= _SAFETY_FLOOR_MB:
            return (
                f"dừng sớm: RAM trống chỉ còn {memory.available / _MB:.0f}MB, "
                f"dưới mức an toàn {_SAFETY_FLOOR_MB}MB"
            )

        try:
            # Ghi vào từng trang nhớ, nếu không Linux chỉ hứa cấp mà chưa cấp thật
            block = bytearray(_CHUNK_MB * _MB)
            block[::4096] = b"\x01" * len(block[::4096])
            blocks.append(block)
        except MemoryError:
            return "dừng sớm: hệ thống từ chối cấp thêm bộ nhớ"


def run(plan: StressPlan, on_progress=None) -> str:
    """Tạo tải theo kế hoạch rồi thả. Trả về câu tóm tắt chuyện đã xảy ra."""
    stop_at = time.time() + plan.duration_seconds
    blocks: list[bytearray] = []
    workers: list[multiprocessing.Process] = []
    note = None

    try:
        for _ in range(plan.cpu_workers):
            proc = multiprocessing.Process(target=_spin_cpu, args=(stop_at,), daemon=True)
            proc.start()
            workers.append(proc)

        note = _grab_memory(plan.target_memory_pct, blocks)

        # Giữ tải cho tới hết giờ để daemon kịp xác nhận và bắn cảnh báo
        while time.time() < stop_at:
            if on_progress:
                memory = psutil.virtual_memory()
                on_progress(
                    int(stop_at - time.time()),
                    memory.percent,
                    psutil.cpu_percent(interval=None),
                )
            time.sleep(1)
    finally:
        # Thả RAM trước, rồi mới dọn tiến trình — thứ tự này giúp máy hồi nhanh hơn
        blocks.clear()
        for proc in workers:
            if proc.is_alive():
                proc.terminate()
        for proc in workers:
            proc.join(timeout=3)

    return note or "đã tạo tải đủ mức và giữ hết thời gian"
