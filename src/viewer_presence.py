"""Cho daemon biết có ai đang mở dashboard hay không.

Vì sao cần: đo mỗi 2 giây cho mượt chỉ có ý nghĩa khi có người đang nhìn. Lúc
không ai xem mà vẫn đo dày thì chỉ tốn pin và phình cơ sở dữ liệu — nhưng cũng
không thể tắt hẳn, vì vẫn phải bắt được lúc máy sắp quá tải.

Cách làm: web chạm vào một file rỗng mỗi khi dashboard hỏi số liệu; daemon đọc
thời điểm sửa đổi của file đó. Không cần cổng, không cần khoá, không ghi SQLite
ở đường đi nóng — hai tiến trình chỉ chia nhau một con số duy nhất.
"""

from __future__ import annotations

import time
from pathlib import Path

from .config import VIEWER_PING_PATH, ensure_dirs

# Chạm file nhiều nhất mỗi ngần này giây. Dashboard hỏi mỗi 2 giây, nhưng ghi
# đĩa mỗi 2 giây suốt cả ngày là vô ích — daemon chỉ cần biết "còn trong cửa sổ".
_MIN_TOUCH_INTERVAL = 3.0

_last_touch = 0.0


def touch(path: Path | None = None) -> None:
    """Đánh dấu 'vừa có người xem'. Gọi từ web mỗi lần dashboard hỏi số liệu."""
    global _last_touch

    now = time.monotonic()
    if now - _last_touch < _MIN_TOUCH_INTERVAL:
        return
    _last_touch = now

    target = path or VIEWER_PING_PATH
    try:
        ensure_dirs()
        target.touch(exist_ok=True)
    except OSError:
        # Không ghi được thì daemon cứ chạy nhịp thưa — chậm hơn chứ không hỏng
        pass


def seconds_since_last_view(path: Path | None = None) -> float | None:
    """Bao lâu rồi không ai xem. None = chưa từng có ai mở dashboard."""
    target = path or VIEWER_PING_PATH
    try:
        return max(0.0, time.time() - target.stat().st_mtime)
    except OSError:
        return None


def is_being_watched(window_seconds: int, path: Path | None = None) -> bool:
    """Có ai đang mở dashboard trong cửa sổ thời gian vừa qua không."""
    elapsed = seconds_since_last_view(path)
    return elapsed is not None and elapsed <= window_seconds
