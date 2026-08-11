"""Kiểm thử lớp chống spam cảnh báo.

Đây là phần dễ sai nhất và hậu quả nặng nhất: báo thiếu thì mất tác dụng,
báo thừa thì cả team tắt thông báo.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import Settings  # noqa: E402
from src.notifier import AlertGate  # noqa: E402
from src.threshold_engine import LEVEL_CRITICAL, LEVEL_OK, LEVEL_WARNING  # noqa: E402


@pytest.fixture
def gate(monkeypatch) -> AlertGate:
    """Gate với confirm_samples=3, cooldown 15 phút, chưa có cảnh báo nào trước đó.

    Ngưỡng để mức "đang căng" cho các test về cơ chế xác nhận và cooldown — chúng
    kiểm tra máy móc của gate, không phải chuyện mức nào đáng báo. Ngưỡng mặc định
    thật (chỉ báo khi quá tải) được kiểm riêng ở nhóm test cuối file.
    """
    settings = Settings()
    settings.confirm_samples = 3
    settings.alert_cooldown_minutes = 15
    settings.min_alert_level = "warning"
    monkeypatch.setattr("src.notifier.state_store.last_alert", lambda level=None: None)
    return AlertGate(settings)


@pytest.fixture
def gate_chi_bao_qua_tai(monkeypatch) -> AlertGate:
    """Gate theo cấu hình mặc định thật: chỉ làm phiền khi máy QUÁ TẢI."""
    settings = Settings()
    settings.confirm_samples = 3
    settings.min_alert_level = "critical"
    monkeypatch.setattr("src.notifier.state_store.last_alert", lambda level=None: None)
    return AlertGate(settings)


def test_spike_nhat_thoi_khong_bao(gate):
    """1-2 lần đo warning rồi về ok ngay -> tuyệt đối không được báo.

    Đây là tình huống phổ biến nhất trên máy dev: mở IDE, chạy build, CPU vọt
    lên 3 giây rồi về. Báo những cái này là con đường nhanh nhất khiến cả team
    tắt thông báo.
    """
    assert gate.observe(LEVEL_WARNING) is None
    assert gate.observe(LEVEL_WARNING) is None  # mới 2/3 lần xác nhận
    assert gate.observe(LEVEL_OK) is None
    assert gate.last_notified_level == LEVEL_OK


def test_may_sap_treo_thi_bao_ngay_khong_cho_xac_nhan(gate):
    """Mức nguy cấp là ngoại lệ: chờ đủ 3 lần đo (15 giây) là quá muộn."""
    assert gate.observe(LEVEL_CRITICAL) == LEVEL_CRITICAL


def test_warning_lien_tuc_thi_bao(gate):
    """Warning giữ đủ confirm_samples lần -> phải báo đúng 1 lần."""
    results = [gate.observe(LEVEL_WARNING) for _ in range(5)]
    assert LEVEL_WARNING in results, "Warning kéo dài phải sinh cảnh báo"


def test_leo_thang_bo_qua_cooldown(gate, monkeypatch):
    """warning -> critical phải báo ngay dù vừa báo warning xong."""
    for _ in range(3):
        gate.observe(LEVEL_WARNING)

    # Giả lập vừa có cảnh báo cách đây 1 phút (chưa hết cooldown 15 phút)
    monkeypatch.setattr(
        "src.notifier.state_store.last_alert",
        lambda level=None: {
            "created_at": (datetime.now() - timedelta(minutes=1)).isoformat(timespec="seconds")
        },
    )
    assert gate.observe(LEVEL_CRITICAL) == LEVEL_CRITICAL


def test_cooldown_chan_bao_trung_lap(gate, monkeypatch):
    """Cùng mức warning, vừa báo 1 phút trước -> im lặng."""
    for _ in range(3):
        gate.observe(LEVEL_WARNING)

    monkeypatch.setattr(
        "src.notifier.state_store.last_alert",
        lambda level=None: {
            "created_at": (datetime.now() - timedelta(minutes=1)).isoformat(timespec="seconds")
        },
    )
    assert gate.observe(LEVEL_WARNING) is None


def test_cooldown_het_han_thi_bao_lai(gate, monkeypatch):
    for _ in range(3):
        gate.observe(LEVEL_WARNING)

    monkeypatch.setattr(
        "src.notifier.state_store.last_alert",
        lambda level=None: {
            "created_at": (datetime.now() - timedelta(minutes=20)).isoformat(timespec="seconds")
        },
    )
    assert gate.observe(LEVEL_WARNING) == LEVEL_WARNING


def test_bao_hoi_phuc_dung_mot_lan(gate):
    """Sau khi đã báo sự cố, quay về ok -> báo 'đã ổn' đúng 1 lần rồi im."""
    for _ in range(3):
        gate.observe(LEVEL_WARNING)

    recovered = [gate.observe(LEVEL_OK) for _ in range(5)]
    assert recovered.count(LEVEL_OK) == 1, "Chỉ được báo hồi phục 1 lần"


def test_khong_bao_hoi_phuc_neu_chua_tung_bao(gate):
    """Máy ổn từ đầu -> không được gửi tin 'đã trở lại bình thường'."""
    assert all(gate.observe(LEVEL_OK) is None for _ in range(5))


# ---------- Ngưỡng đáng làm phiền (MIN_ALERT_LEVEL) ----------

def test_khong_bao_muc_dang_cang_khi_nguong_la_qua_tai(gate_chi_bao_qua_tai):
    """Máy dev căng vài chục lần mỗi ngày — báo hết thì cả team tắt thông báo."""
    results = [gate_chi_bao_qua_tai.observe(LEVEL_WARNING) for _ in range(10)]
    assert all(r is None for r in results)


def test_van_bao_khi_qua_tai(gate_chi_bao_qua_tai):
    for _ in range(3):
        gate_chi_bao_qua_tai.observe(LEVEL_WARNING)
    assert gate_chi_bao_qua_tai.observe(LEVEL_CRITICAL) == LEVEL_CRITICAL


def test_khong_bao_hoi_phuc_neu_chua_tung_bao_gi(gate_chi_bao_qua_tai):
    """Căng rồi hết căng mà chưa từng báo -> không được gửi tin 'đã ổn'."""
    for _ in range(5):
        gate_chi_bao_qua_tai.observe(LEVEL_WARNING)
    assert all(gate_chi_bao_qua_tai.observe(LEVEL_OK) is None for _ in range(3))


def test_bao_hoi_phuc_sau_khi_da_bao_qua_tai(gate_chi_bao_qua_tai):
    gate_chi_bao_qua_tai.observe(LEVEL_CRITICAL)
    recovered = [gate_chi_bao_qua_tai.observe(LEVEL_OK) for _ in range(4)]
    assert recovered.count(LEVEL_OK) == 1
