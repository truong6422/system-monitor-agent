"""Dự báo "sắp quá tải" — điểm khác biệt lớn nhất so với htop.

htop cho biết máy ĐANG thế nào. Cái người dùng cần là biết TRƯỚC 15 phút rằng
sắp hết RAM, để còn kịp đóng bớt app thay vì ngồi nhìn máy treo.

Cách làm: hồi quy tuyến tính bình phương tối thiểu trên các mẫu gần đây.
Đơn giản, đủ tốt, và giải thích được — không cần mô hình phức tạp cho một
đường cong tăng đều trong 10 phút.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

# Dốc nhỏ hơn ngần này (%/phút) coi như đi ngang — tránh dự báo từ nhiễu
_FLAT_SLOPE = 0.15
# Cần ít nhất ngần này mẫu mới dám vẽ đường xu hướng
_MIN_POINTS = 6


@dataclass
class Trend:
    """Xu hướng của một chỉ số."""

    metric: str
    slope_per_minute: float   # % thay đổi mỗi phút; dương = đang tăng
    current: float
    minutes_to_limit: float | None   # còn bao lâu chạm ngưỡng, None = không chạm
    direction: str            # "tăng" | "giảm" | "ổn định"

    @property
    def is_rising(self) -> bool:
        return self.slope_per_minute > _FLAT_SLOPE


def _linear_slope(points: list[tuple[float, float]]) -> float:
    """Dốc của đường hồi quy y = a + bx, trả b. Mọi x bằng nhau -> 0."""
    count = len(points)
    mean_x = sum(x for x, _ in points) / count
    mean_y = sum(y for _, y in points) / count

    numerator = sum((x - mean_x) * (y - mean_y) for x, y in points)
    denominator = sum((x - mean_x) ** 2 for x, _ in points)
    return numerator / denominator if denominator else 0.0


def analyse(samples: list[dict], metric: str, limit: float = 100.0) -> Trend | None:
    """Tính xu hướng của `metric` và ước lượng khi nào chạm `limit`.

    samples: các dòng từ baseline_store.recent_samples() (cũ -> mới).
    """
    usable = [row for row in samples if metric in row and row[metric] is not None]
    if len(usable) < _MIN_POINTS:
        return None

    try:
        start = datetime.fromisoformat(usable[0]["recorded_at"])
    except (ValueError, KeyError):
        return None

    points: list[tuple[float, float]] = []
    for row in usable:
        try:
            elapsed_min = (datetime.fromisoformat(row["recorded_at"]) - start).total_seconds() / 60
        except (ValueError, KeyError):
            continue
        points.append((elapsed_min, float(row[metric])))

    if len(points) < _MIN_POINTS:
        return None

    slope = _linear_slope(points)
    current = points[-1][1]

    if slope > _FLAT_SLOPE:
        direction = "tăng"
    elif slope < -_FLAT_SLOPE:
        direction = "giảm"
    else:
        direction = "ổn định"

    minutes_to_limit: float | None = None
    if slope > _FLAT_SLOPE and current < limit:
        minutes_to_limit = round((limit - current) / slope, 1)

    return Trend(
        metric=metric,
        slope_per_minute=round(slope, 3),
        current=round(current, 1),
        minutes_to_limit=minutes_to_limit,
        direction=direction,
    )


def predict_ram_exhaustion(samples: list[dict], within_minutes: float,
                           limit_pct: float = 95.0) -> str | None:
    """Câu cảnh báo nếu RAM sắp cạn. None = chưa đáng lo.

    limit_pct 95 chứ không phải 100: qua mốc đó là hệ thống bắt đầu swap dữ dội
    và mọi thao tác đã giật rồi, cảnh báo lúc 100% là quá muộn.
    """
    trend = analyse(samples, "memory_pct", limit=limit_pct)
    if not trend or trend.minutes_to_limit is None:
        return None
    if trend.minutes_to_limit > within_minutes:
        return None

    return (
        f"RAM đang tăng đều {trend.slope_per_minute:.1f}%/phút, "
        f"hiện {trend.current:.0f}%. Với đà này còn khoảng "
        f"{trend.minutes_to_limit:.0f} phút nữa là cạn."
    )


def predict_disk_full(samples: list[dict], within_hours: float,
                      limit_pct: float = 98.0) -> str | None:
    """Câu cảnh báo nếu ổ đĩa sắp đầy. Ổ đĩa tăng chậm nên tính theo giờ."""
    trend = analyse(samples, "disk_pct", limit=limit_pct)
    if not trend or trend.minutes_to_limit is None:
        return None

    hours_left = trend.minutes_to_limit / 60
    if hours_left > within_hours:
        return None

    return (
        f"Ổ đĩa đang đầy dần, hiện {trend.current:.0f}%. "
        f"Với tốc độ này còn khoảng {hours_left:.0f} giờ nữa là hết chỗ."
    )
