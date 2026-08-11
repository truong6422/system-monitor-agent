"""Học mức "bình thường" của CHÍNH máy này để phát hiện bất thường.

Vì sao cần: 87% RAM có thể hoàn toàn bình thường trên máy dev mở sẵn 3 IDE,
nhưng lại là dấu hiệu rò rỉ bộ nhớ trên máy văn phòng. Ngưỡng cứng không phân
biệt được hai trường hợp đó — lịch sử thì có.

Dùng trung vị (median) chứ không phải trung bình: 1 lần build nặng kéo trung bình
lên cao suốt cả tuần, còn trung vị thì miễn nhiễm với ngoại lệ.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median

from .db import connect as _connect, init_db  # noqa: F401 - init_db tái xuất cho tiện dùng


@dataclass
class Baseline:
    """Mức bình thường của một chỉ số."""

    metric: str
    typical: float      # trung vị
    sample_count: int
    reliable: bool      # đủ mẫu để tin chưa

    def spike_factor(self, current: float) -> float:
        """Hiện tại gấp mấy lần bình thường. Nền quá nhỏ thì trả 1.0 tránh chia 0."""
        if not self.reliable or self.typical < 1.0:
            return 1.0
        return round(current / self.typical, 2)


def record(snapshot: dict) -> None:
    """Ghi 1 mẫu vào lịch sử. Gọi mỗi vòng lặp."""
    now = datetime.now()
    disks = snapshot.get("disks") or []
    worst_disk = max((disk["percent"] for disk in disks), default=0.0)

    with _connect() as conn:
        conn.execute(
            "INSERT INTO samples (recorded_at, hour_of_day, cpu_percent, memory_pct,"
            " swap_pct, disk_pct, load_ratio) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                now.isoformat(timespec="seconds"),
                now.hour,
                snapshot["cpu"]["percent"],
                snapshot["memory"]["percent"],
                snapshot["swap"]["percent"],
                worst_disk,
                snapshot["cpu"]["load_ratio"],
            ),
        )
        conn.executemany(
            "INSERT INTO app_samples (recorded_at, app_name, memory_mb, cpu_percent)"
            " VALUES (?, ?, ?, ?)",
            [
                (now.isoformat(timespec="seconds"), app["name"], app["memory_mb"],
                 app["cpu_percent"])
                for app in snapshot.get("top_apps", [])
            ],
        )


def baseline_for(metric: str, hour: int | None = None, min_samples: int = 30) -> Baseline:
    """Mức bình thường của một chỉ số, ưu tiên cùng khung giờ.

    Cùng khung giờ vì máy lúc 9h sáng (vừa bật) khác hẳn lúc 15h (mở đủ thứ).
    Không đủ mẫu cùng giờ thì lùi về toàn bộ lịch sử.
    """
    allowed = {"cpu_percent", "memory_pct", "swap_pct", "disk_pct", "load_ratio"}
    if metric not in allowed:
        raise ValueError(f"Chỉ số không hợp lệ: {metric}")

    with _connect() as conn:
        values: list[float] = []
        if hour is not None:
            rows = conn.execute(
                f"SELECT {metric} AS v FROM samples WHERE hour_of_day = ?", (hour,)
            ).fetchall()
            values = [row["v"] for row in rows]

        if len(values) < min_samples:
            rows = conn.execute(f"SELECT {metric} AS v FROM samples").fetchall()
            values = [row["v"] for row in rows]

    if not values:
        return Baseline(metric=metric, typical=0.0, sample_count=0, reliable=False)

    return Baseline(
        metric=metric,
        typical=round(median(values), 1),
        sample_count=len(values),
        reliable=len(values) >= min_samples,
    )


def app_baseline(app_name: str, min_samples: int = 30) -> Baseline:
    """Mức RAM bình thường của một app, để nói được 'Chrome gấp 3 lần thường ngày'."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT memory_mb AS v FROM app_samples WHERE app_name = ?", (app_name,)
        ).fetchall()

    values = [row["v"] for row in rows]
    if not values:
        return Baseline(metric=app_name, typical=0.0, sample_count=0, reliable=False)
    return Baseline(
        metric=app_name,
        typical=round(median(values), 1),
        sample_count=len(values),
        reliable=len(values) >= min_samples,
    )


def recent_samples(minutes: int) -> list[dict]:
    """Các mẫu trong N phút gần đây, cũ -> mới. Dùng để tính xu hướng."""
    since = (datetime.now() - timedelta(minutes=minutes)).isoformat(timespec="seconds")
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM samples WHERE recorded_at >= ? ORDER BY recorded_at ASC", (since,)
        ).fetchall()
    return [dict(row) for row in rows]


def app_history(minutes: int, top: int = 5) -> list[dict]:
    """Diễn biến RAM của các app ngốn nhiều nhất trong N phút qua.

    Dùng để nhìn ra app đang phình dần — thứ mà một con số tại một thời điểm
    không bao giờ cho thấy.
    """
    since = (datetime.now() - timedelta(minutes=minutes)).isoformat(timespec="seconds")

    with _connect() as conn:
        # Chọn app theo mức RAM trung bình trong khoảng, không theo giá trị tức thời:
        # app vừa vọt lên 1 giây không đáng chiếm chỗ của app nặng suốt cả giờ.
        names = [
            row["app_name"]
            for row in conn.execute(
                "SELECT app_name, AVG(memory_mb) AS avg_mb FROM app_samples"
                " WHERE recorded_at >= ? GROUP BY app_name"
                " ORDER BY avg_mb DESC LIMIT ?",
                (since, top),
            ).fetchall()
        ]
        if not names:
            return []

        placeholders = ",".join("?" * len(names))
        rows = conn.execute(
            f"SELECT app_name, recorded_at, memory_mb FROM app_samples"
            f" WHERE recorded_at >= ? AND app_name IN ({placeholders})"
            f" ORDER BY recorded_at ASC",
            (since, *names),
        ).fetchall()

    grouped: dict[str, list[dict]] = {name: [] for name in names}
    for row in rows:
        grouped[row["app_name"]].append(
            {"at": row["recorded_at"], "memory_mb": round(row["memory_mb"], 1)}
        )
    return [{"name": name, "points": points} for name, points in grouped.items()]


def prune(retention_days: int) -> int:
    """Xoá mẫu cũ. Trả số dòng đã xoá. Gọi định kỳ để DB không phình mãi."""
    cutoff = (datetime.now() - timedelta(days=retention_days)).isoformat(timespec="seconds")
    with _connect() as conn:
        deleted = conn.execute("DELETE FROM samples WHERE recorded_at < ?", (cutoff,)).rowcount
        conn.execute("DELETE FROM app_samples WHERE recorded_at < ?", (cutoff,))
    return deleted
