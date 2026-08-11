"""Kiểm thử chấm ngưỡng và dự báo xu hướng."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import threshold_engine, trend_predictor  # noqa: E402
from src.collectors.friendly_names import identify  # noqa: E402
from src.config import Thresholds  # noqa: E402
from src.threshold_engine import LEVEL_CRITICAL, LEVEL_OK, LEVEL_WARNING  # noqa: E402


def _snapshot(memory_pct=50.0, available_gb=8.0, cpu_pct=20.0, swap_pct=0.0,
              load_ratio=0.3, disk_pct=40.0) -> dict:
    return {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "cpu": {"percent": cpu_pct, "per_core": [], "core_count": 8,
                "load_1m": 1.0, "load_5m": 1.0, "load_15m": 1.0, "load_ratio": load_ratio},
        "memory": {"total_gb": 16.0, "used_gb": 8.0, "available_gb": available_gb,
                   "available_mb": available_gb * 1024, "percent": memory_pct},
        "swap": {"total_gb": 8.0, "used_gb": 1.0, "percent": swap_pct},
        "disks": [{"mount": "/", "device": "/dev/sda1", "fstype": "ext4", "total_gb": 500,
                   "used_gb": 200, "free_gb": 300, "percent": disk_pct}],
        "network": {"bytes_sent": 0, "bytes_recv": 0, "monotonic": 0.0},
        "temperature": None, "gpus": None, "battery": None,
        "uptime_hours": 5.0, "process_total": 300, "top_apps": [],
    }


@pytest.fixture
def thresholds(monkeypatch) -> Thresholds:
    """Ngưỡng mặc định, tắt dự báo và baseline để test riêng phần chấm ngưỡng."""
    monkeypatch.setattr(threshold_engine, "_predict", lambda _t: [])
    monkeypatch.setattr(threshold_engine, "_detect_anomalies", lambda _s, _t: [])
    return Thresholds(raw={})


def test_may_binh_thuong_thi_ok(thresholds):
    assert threshold_engine.evaluate(_snapshot(), thresholds).level == LEVEL_OK


def test_ram_cao_thi_canh_bao(thresholds):
    result = threshold_engine.evaluate(_snapshot(memory_pct=85.0, available_gb=2.0), thresholds)
    assert result.level == LEVEL_WARNING
    assert "RAM" in result.findings[0].message


def test_ram_con_qua_it_thi_nghiem_trong_du_phan_tram_thap(thresholds):
    """Máy 64GB dùng 80% vẫn còn nhiều; nhưng còn dưới 800MB là nguy dù % bao nhiêu."""
    result = threshold_engine.evaluate(
        _snapshot(memory_pct=70.0, available_gb=0.5), thresholds
    )
    assert result.level == LEVEL_CRITICAL


def test_swap_cao_bao_bang_tieng_nguoi(thresholds):
    result = threshold_engine.evaluate(_snapshot(swap_pct=70.0), thresholds)
    assert result.level == LEVEL_CRITICAL
    # Không được dùng chữ "swap" trong câu gửi tới người dùng cuối
    message = " ".join(f.message for f in result.findings)
    assert "swap" not in message.lower() or "mượn" in message


def test_load_cao_bat_duoc_du_cpu_thap(thresholds):
    """CPU 30% nhưng hàng đợi gấp 2.5 lần số nhân -> máy vẫn giật vì nghẽn I/O."""
    result = threshold_engine.evaluate(_snapshot(cpu_pct=30.0, load_ratio=2.5), thresholds)
    assert result.level == LEVEL_CRITICAL
    assert any(f.metric == "load" for f in result.findings)


def test_o_dia_gan_day(thresholds):
    result = threshold_engine.evaluate(_snapshot(disk_pct=95.0), thresholds)
    assert result.level == LEVEL_CRITICAL


# ---------- Dự báo ----------

def _rising_samples(start_pct: float, slope_per_min: float, count: int = 12) -> list[dict]:
    """Chuỗi mẫu tăng đều, mỗi mẫu cách nhau 1 phút."""
    base = datetime.now() - timedelta(minutes=count)
    return [
        {
            "recorded_at": (base + timedelta(minutes=i)).isoformat(timespec="seconds"),
            "memory_pct": start_pct + slope_per_min * i,
            "disk_pct": 50.0,
            "cpu_percent": 30.0,
        }
        for i in range(count)
    ]


def test_du_bao_ram_sap_can():
    """RAM tăng 2%/phút từ 70% -> khoảng 8 phút nữa chạm 95%."""
    warning = trend_predictor.predict_ram_exhaustion(
        _rising_samples(70.0, 2.0), within_minutes=15
    )
    assert warning is not None
    assert "phút" in warning


def test_khong_du_bao_khi_ram_di_ngang():
    assert trend_predictor.predict_ram_exhaustion(
        _rising_samples(60.0, 0.0), within_minutes=15
    ) is None


def test_khong_du_bao_khi_con_qua_xa():
    """RAM tăng 0.2%/phút từ 40% -> hàng giờ nữa mới đầy, chưa cần báo."""
    assert trend_predictor.predict_ram_exhaustion(
        _rising_samples(40.0, 0.2), within_minutes=15
    ) is None


def test_thieu_du_lieu_thi_khong_doan_bua():
    assert trend_predictor.analyse(_rising_samples(70.0, 2.0, count=3), "memory_pct") is None


# ---------- Dịch tên app ----------

@pytest.mark.parametrize("raw,expected", [
    ("chrome", "Google Chrome"),
    ("chromium", "Chromium"),          # không được bị "chrome" nuốt
    ("postgres", "PostgreSQL"),
    ("kworker/u32:3", "Hệ điều hành"),
])
def test_dich_ten_app(raw, expected):
    assert identify(raw).name == expected


def test_ten_la_van_doc_duoc():
    """App không có trong danh mục vẫn phải trả tên viết hoa, không rỗng."""
    identity = identify("mystery-app")
    assert identity.name == "Mystery-app"
    assert identity.icon


def test_node_lay_ten_script_cho_cu_the():
    assert "server.js" in identify("node", "/usr/bin/node /app/server.js").name
