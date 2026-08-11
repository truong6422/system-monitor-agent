"""Tổng hợp các phép kiểm tra thành một kết luận về sức khoẻ máy.

Tầng này hoàn toàn deterministic — chạy bằng Python, không cần Claude. Nhờ vậy
cảnh báo vẫn hoạt động khi hết quota hoặc mất mạng; Claude chỉ thêm phần diễn giải.

Các phép kiểm tra từng chỉ số nằm ở threshold_checks.py.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import baseline_store, threshold_checks, trend_predictor
from .config import Thresholds
from .threshold_checks import (
    LEVEL_CRITICAL,
    LEVEL_OK,
    LEVEL_WARNING,
    SEVERITY,
    Finding,
)

__all__ = [
    "LEVEL_OK", "LEVEL_WARNING", "LEVEL_CRITICAL", "LEVEL_LABELS",
    "Finding", "Assessment", "evaluate",
]

LEVEL_LABELS = {
    LEVEL_OK: "Bình thường",
    LEVEL_WARNING: "Đang căng",
    LEVEL_CRITICAL: "Quá tải",
}


@dataclass
class Assessment:
    """Kết luận tổng thể về sức khoẻ máy."""

    level: str
    findings: list[Finding] = field(default_factory=list)
    predictions: list[str] = field(default_factory=list)
    anomalies: list[str] = field(default_factory=list)

    @property
    def label(self) -> str:
        return LEVEL_LABELS[self.level]

    @property
    def has_issue(self) -> bool:
        return self.level != LEVEL_OK

    def to_dict(self) -> dict:
        return {
            "level": self.level,
            "label": self.label,
            "findings": [
                {"level": f.level, "metric": f.metric, "message": f.message, "value": f.value}
                for f in self.findings
            ],
            "predictions": self.predictions,
            "anomalies": self.anomalies,
        }


def evaluate(snapshot: dict, thresholds: Thresholds) -> Assessment:
    """Chấm điểm một snapshot. Không gọi Claude, không I/O mạng."""
    findings: list[Finding] = []
    for check in threshold_checks.ALL_CHECKS:
        findings += check(snapshot, thresholds)

    level = max((f.level for f in findings), key=lambda lvl: SEVERITY[lvl], default=LEVEL_OK)
    assessment = Assessment(level=level, findings=findings)
    assessment.predictions = _predict(thresholds)
    assessment.anomalies = _detect_anomalies(snapshot, thresholds)

    # Dự báo tự nó đủ đáng quan tâm để nâng mức lên "đang căng" dù hiện tại chưa vượt
    if assessment.predictions and assessment.level == LEVEL_OK:
        assessment.level = LEVEL_WARNING
    return assessment


def _predict(t: Thresholds) -> list[str]:
    """Cảnh báo sớm dựa trên xu hướng. Lỗi đọc lịch sử không được chặn việc chấm điểm."""
    if not t.flag("prediction.enabled", True):
        return []

    try:
        samples = baseline_store.recent_samples(int(t.num("prediction.window_minutes", 10)))
    except Exception as exc:  # noqa: BLE001 - thiếu lịch sử không phải lỗi chí mạng
        print(f"[WARN] Không đọc được lịch sử để dự báo: {exc}")
        return []

    predictions = [
        trend_predictor.predict_ram_exhaustion(
            samples, t.num("prediction.ram_exhaust_within_minutes", 15)
        ),
        trend_predictor.predict_disk_full(
            samples, t.num("prediction.disk_full_within_hours", 24)
        ),
    ]
    return [text for text in predictions if text]


def _detect_anomalies(snapshot: dict, t: Thresholds) -> list[str]:
    """So với thói quen của máy: 'Chrome đang ăn gấp 3 lần bình thường'."""
    if not t.flag("baseline.enabled", True):
        return []

    min_samples = int(t.num("baseline.min_samples", 30))
    multiplier = t.num("baseline.spike_multiplier", 2.5)
    anomalies: list[str] = []

    try:
        for app in snapshot.get("top_apps", [])[:5]:
            base = baseline_store.app_baseline(app["name"], min_samples)
            factor = base.spike_factor(app["memory_mb"])
            if factor >= multiplier:
                anomalies.append(
                    f"{app['name']} đang dùng {app['memory_mb'] / 1024:.1f}GB RAM, "
                    f"gấp {factor:.1f} lần mức thường ngày ({base.typical / 1024:.1f}GB)."
                )
    except Exception as exc:  # noqa: BLE001
        print(f"[WARN] Không so được với mức bình thường: {exc}")

    return anomalies
