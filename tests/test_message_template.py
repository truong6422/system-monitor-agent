"""Kiểm thử phần dựng tin nhắn từ config/teams-message.yaml.

Đây là file người dùng sẽ sửa nhiều nhất, nên phải chắc chắn: sửa sai thì báo lỗi
rõ ràng, thiếu biến thì vẫn gửi được, và mẫu thật trong repo luôn dùng được.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import message_template  # noqa: E402
from src.config import Settings  # noqa: E402

SNAPSHOT = {
    "memory": {"percent": 87.4, "available_gb": 1.15, "total_gb": 15.0},
    "cpu": {"percent": 93.2, "core_count": 12, "load_ratio": 1.8},
    "swap": {"percent": 52.0, "used_gb": 4.2},
    "disks": [{"mount": "/", "percent": 62.0, "free_gb": 90.0},
              {"mount": "/home", "percent": 91.0, "free_gb": 40.0}],
    "top_apps": [{"name": "Google Chrome", "memory_mb": 5324.8, "memory_pct": 34.7}],
    "temperature": {"current_c": 78.0},
    "uptime_hours": 7.5,
    "process_total": 480,
}

ANALYSIS = {
    "headline": "Chrome ngốn quá nhiều RAM",
    "explanation": "Chrome đang giữ 5.2GB.",
    "advice": ["Đóng bớt tab", "Khởi động lại Chrome"],
}

ASSESSMENT = {"level": "warning", "predictions": ["RAM sắp cạn"], "anomalies": []}


@pytest.fixture
def variables() -> dict:
    return message_template.build_variables(
        SNAPSHOT, ANALYSIS, ASSESSMENT, Settings(), "warning"
    )


# ---------- Biến ----------

def test_so_lieu_duoc_lam_tron_de_doc(variables):
    assert variables["ram_pct"] == "87"
    assert variables["ram_free_gb"] == "1.1"
    assert variables["cpu_pct"] == "93"
    assert variables["top_app_gb"] == "5.2"


def test_chon_dung_o_dia_day_nhat(variables):
    """Ổ /home đầy 91% mới là ổ đáng báo, không phải ổ / 62%."""
    assert variables["disk_worst"] == "/home"
    assert variables["disk_pct"] == "91"


def test_hai_kieu_trinh_bay_loi_khuyen(variables):
    assert variables["advice"] == "- Đóng bớt tab\n- Khởi động lại Chrome"
    assert variables["advice_inline"] == "(1) Đóng bớt tab (2) Khởi động lại Chrome"


def test_thieu_du_lieu_thi_hien_gach_chu_khong_no():
    """Snapshot rỗng vẫn phải dựng được tin — thà thiếu số còn hơn không gửi."""
    variables = message_template.build_variables({}, {}, {}, Settings(), "ok")
    assert variables["ram_pct"] == "—"
    assert variables["top_app"] == "—"


# ---------- Dựng payload ----------

def test_dien_bien_vao_mau(variables):
    templates = {"alert": {"title": "{icon} {machine}", "text": "RAM {ram_pct}%"}}
    payload = message_template.render("alert", variables, templates)
    assert payload["title"].startswith("⚠️")
    assert payload["text"] == "RAM 87%"


def test_bien_khong_ton_tai_khong_lam_hong_tin(variables):
    """Gõ nhầm tên biến thì hiện dấu gạch, tuyệt đối không được ném lỗi."""
    templates = {"alert": {"text": "{bien_go_nham} và {ram_pct}%"}}
    payload = message_template.render("alert", variables, templates)
    assert payload["text"] == "— và 87%"


def test_giu_nguyen_cau_truc_long_nhau(variables):
    """Adaptive Card có object lồng object — phải điền được biến ở mọi tầng."""
    templates = {"alert": {
        "attachments": [{"content": {"body": [{"text": "CPU {cpu_pct}%"}]}}],
    }}
    payload = message_template.render("alert", variables, templates)
    assert payload["attachments"][0]["content"]["body"][0]["text"] == "CPU 93%"


def test_them_truong_tuy_y(variables):
    """Người dùng thêm trường lạ cho flow của họ -> phải đi thẳng vào payload."""
    templates = {"alert": {"truongRiengCuaToi": "{machine}", "soNguyen": 42}}
    payload = message_template.render("alert", variables, templates)
    assert payload["truongRiengCuaToi"] == Settings().machine_label
    assert payload["soNguyen"] == 42, "Giá trị không phải chuỗi phải giữ nguyên kiểu"


def test_mau_khong_ton_tai_thi_bao_ro(variables):
    with pytest.raises(message_template.TemplateError) as exc:
        message_template.render("mau-khong-co", variables, {"alert": {}})
    assert "mau-khong-co" in str(exc.value)


# ---------- File thật trong repo ----------

def test_file_mau_that_dung_dinh_dang():
    templates = message_template.load()
    for kind in ("alert", "recovered", "test"):
        assert kind in templates, f"Thiếu mẫu '{kind}' trong config/teams-message.yaml"


def test_ca_ba_mau_that_deu_dung_duoc(variables):
    """Mẫu trong repo phải dựng ra payload hợp lệ, không sót biến gõ sai."""
    templates = message_template.load()
    for kind in ("alert", "recovered", "test"):
        payload = message_template.render(kind, variables, templates)
        assert payload.get("title"), f"Mẫu '{kind}' thiếu title"
        assert payload.get("text"), f"Mẫu '{kind}' thiếu text"


def test_yaml_hong_thi_bao_loi_ro(tmp_path):
    bad = tmp_path / "hong.yaml"
    bad.write_text("alert:\n  title: [chưa đóng ngoặc\n", encoding="utf-8")
    with pytest.raises(message_template.TemplateError):
        message_template.load(bad)


def test_thieu_file_thi_van_gui_duoc(tmp_path, variables):
    """Xoá nhầm file mẫu thì vẫn phải gửi được tin tối thiểu."""
    templates = message_template.load(tmp_path / "khong-ton-tai.yaml")
    payload = message_template.render("alert", variables, templates)
    assert payload["title"]


def test_yaml_hop_le_theo_chuan(tmp_path):
    """Đảm bảo file thật parse được bằng yaml chuẩn, không phụ thuộc code riêng."""
    raw = yaml.safe_load(message_template.TEMPLATE_PATH.read_text(encoding="utf-8"))
    assert isinstance(raw, dict)
