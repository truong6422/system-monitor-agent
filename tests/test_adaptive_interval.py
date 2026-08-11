"""Kiểm thử nhịp đo thích ứng và tín hiệu 'có người đang xem dashboard'."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import viewer_presence  # noqa: E402
from src.config import Settings, Thresholds  # noqa: E402
from src.monitor_daemon import MonitorDaemon  # noqa: E402
from src.threshold_engine import LEVEL_CRITICAL, LEVEL_OK, LEVEL_WARNING  # noqa: E402


@pytest.fixture
def ping_file(tmp_path) -> Path:
    return tmp_path / "viewer-ping"


@pytest.fixture
def daemon() -> MonitorDaemon:
    settings = Settings()
    settings.sample_interval_active = 2
    settings.sample_interval_idle = 15
    settings.viewer_window_seconds = 20
    return MonitorDaemon(settings, Thresholds(raw={}))


# ---------- Tín hiệu người xem ----------

def test_chua_ai_mo_dashboard(ping_file):
    assert viewer_presence.seconds_since_last_view(ping_file) is None
    assert viewer_presence.is_being_watched(20, ping_file) is False


def test_vua_co_nguoi_xem(ping_file):
    ping_file.touch()
    assert viewer_presence.is_being_watched(20, ping_file) is True


def test_nguoi_xem_da_dong_tab(ping_file):
    """Chạm file rồi lùi thời gian sửa đổi về quá khứ = đã đóng tab từ lâu."""
    ping_file.touch()
    old = time.time() - 120
    os.utime(ping_file, (old, old))
    assert viewer_presence.is_being_watched(20, ping_file) is False


# ---------- Nhịp đo ----------

def test_khong_ai_xem_thi_do_thua(daemon, monkeypatch):
    monkeypatch.setattr(viewer_presence, "is_being_watched", lambda *a, **k: False)
    daemon.last_level = LEVEL_OK
    assert daemon.current_interval() == 15


def test_dang_mo_dashboard_thi_do_day(daemon, monkeypatch):
    monkeypatch.setattr(viewer_presence, "is_being_watched", lambda *a, **k: True)
    daemon.last_level = LEVEL_OK
    assert daemon.current_interval() == 2


def test_may_qua_tai_thi_luon_do_day(daemon, monkeypatch):
    """Đang quá tải là lúc cần số liệu dày nhất, kể cả khi không ai nhìn."""
    monkeypatch.setattr(viewer_presence, "is_being_watched", lambda *a, **k: False)
    daemon.last_level = LEVEL_CRITICAL
    assert daemon.current_interval() == 2


def test_may_cang_nhung_khong_ai_xem_van_do_thua(daemon, monkeypatch):
    """Mức 'đang căng' chưa đủ để bật nhịp dày — nếu không máy dev sẽ đo dày cả ngày."""
    monkeypatch.setattr(viewer_presence, "is_being_watched", lambda *a, **k: False)
    daemon.last_level = LEVEL_WARNING
    assert daemon.current_interval() == 15


def test_khong_ghi_de_lien_tuc(ping_file, monkeypatch):
    """touch() phải tự giới hạn tần suất, không ghi đĩa mỗi lần dashboard hỏi."""
    monkeypatch.setattr(viewer_presence, "_last_touch", 0.0)
    viewer_presence.touch(ping_file)
    first = ping_file.stat().st_mtime_ns

    viewer_presence.touch(ping_file)  # gọi lại ngay lập tức
    assert ping_file.stat().st_mtime_ns == first, "Gọi liên tiếp không được ghi lại file"
