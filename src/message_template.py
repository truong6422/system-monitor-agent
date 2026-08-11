"""Dựng nội dung tin nhắn từ config/teams-message.yaml.

Vì sao tách ra file cấu hình: mỗi flow Power Automate đọc một bộ trường khác nhau,
và mỗi người muốn tin nhắn dài ngắn khác nhau. Nhét cứng vào code thì đổi một chữ
cũng phải sửa Python rồi khởi động lại — trong khi đây thuần tuý là chuyện trình bày.

Toàn bộ payload JSON gửi đi được lấy từ file YAML, kể cả TÊN các trường. Muốn thêm
trường cho flow đọc thì thêm vào YAML, không cần đụng vào đây.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from .config import PROJECT_ROOT, Settings

TEMPLATE_PATH = PROJECT_ROOT / "config" / "teams-message.yaml"

# Hiện ra thay cho biến không có dữ liệu — tốt hơn là để trống hoặc nổ lỗi
_MISSING = "—"

_ICONS = {"ok": "✅", "warning": "⚠️", "critical": "🔴"}
_LABELS = {"ok": "Bình thường", "warning": "Đang căng", "critical": "Quá tải"}

# Dùng khi thiếu file YAML — vẫn gửi được tin tối thiểu thay vì im lặng
_FALLBACK = {
    "alert": {"title": "{icon} {machine}: {headline}", "text": "{explanation}"},
    "recovered": {"title": "✅ {machine}: máy đã trở lại bình thường", "text": "Đã hết căng."},
    "test": {"title": "🔧 {machine}: thử kết nối", "text": "Tin thử từ ứng dụng giám sát máy."},
}


class TemplateError(RuntimeError):
    """File mẫu tin nhắn sai định dạng."""


def load(path: Path | None = None) -> dict:
    """Đọc file mẫu. Thiếu file thì dùng mẫu tối thiểu, không chặn việc gửi."""
    cfg_path = path or TEMPLATE_PATH
    if not cfg_path.exists():
        print(f"[WARN] Không thấy {cfg_path} — dùng mẫu tin nhắn mặc định.")
        return dict(_FALLBACK)

    try:
        raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise TemplateError(f"{cfg_path} không phải YAML hợp lệ: {exc}") from exc

    if not isinstance(raw, dict):
        raise TemplateError(f"{cfg_path} phải là object YAML ở cấp cao nhất.")
    return {**_FALLBACK, **raw}


class _SafeDict(dict):
    """Biến lạ trong mẫu không làm nổ format() — hiện dấu gạch thay vì crash."""

    def __missing__(self, key: str) -> str:
        return _MISSING


def _fill(node: Any, variables: dict) -> Any:
    """Điền biến vào mọi chuỗi, kể cả chuỗi nằm sâu trong object/mảng lồng nhau."""
    if isinstance(node, str):
        try:
            return node.format_map(_SafeDict(variables)).strip()
        except (ValueError, IndexError):
            # Mẫu có ngoặc nhọn lạc (ví dụ JSON viết tay) -> giữ nguyên
            return node
    if isinstance(node, dict):
        return {key: _fill(value, variables) for key, value in node.items()}
    if isinstance(node, list):
        return [_fill(item, variables) for item in node]
    return node


def build_variables(snapshot: dict, analysis: dict, assessment: dict,
                    settings: Settings, level: str) -> dict:
    """Gom mọi số liệu thành các biến phẳng để mẫu dùng được."""
    memory = snapshot.get("memory") or {}
    cpu = snapshot.get("cpu") or {}
    swap = snapshot.get("swap") or {}
    disks = snapshot.get("disks") or []
    top_apps = snapshot.get("top_apps") or []
    now = datetime.now()

    worst_disk = max(disks, key=lambda d: d["percent"]) if disks else {}
    top_app = top_apps[0] if top_apps else {}
    advice = analysis.get("advice") or []

    def num(value: Any, digits: int = 0) -> str:
        if value is None:
            return _MISSING
        try:
            return f"{float(value):.{digits}f}"
        except (TypeError, ValueError):
            return _MISSING

    return {
        "icon": _ICONS.get(level, "•"),
        "level": level,
        "level_label": _LABELS.get(level, level),
        "headline": analysis.get("headline") or "Máy có dấu hiệu bất thường",
        "explanation": analysis.get("explanation") or "",

        "machine": settings.machine_label,
        "time": now.strftime("%H:%M"),
        "date": now.strftime("%d/%m/%Y"),
        "uptime_hours": num(snapshot.get("uptime_hours"), 1),
        "dashboard_url": settings.dashboard_url,

        # Hai kiểu trình bày lời khuyên: xuống dòng hoặc gộp một dòng.
        # Cần cả hai vì Adaptive Card nuốt mất ký tự xuống dòng, còn tin nhắn
        # thường thì đọc dạng danh sách dễ hơn nhiều.
        "advice": "\n".join(f"- {tip}" for tip in advice) or _MISSING,
        "advice_inline": " ".join(f"({i}) {tip}" for i, tip in enumerate(advice, 1)) or _MISSING,

        "ram_pct": num(memory.get("percent")),
        "ram_free_gb": num(memory.get("available_gb"), 1),
        "ram_total_gb": num(memory.get("total_gb")),

        "cpu_pct": num(cpu.get("percent")),
        "cpu_cores": num(cpu.get("core_count")),
        "load_ratio": num(cpu.get("load_ratio"), 2),

        "swap_pct": num(swap.get("percent")),
        "swap_used_gb": num(swap.get("used_gb"), 1),

        "disk_worst": worst_disk.get("mount", _MISSING),
        "disk_pct": num(worst_disk.get("percent")),
        "disk_free_gb": num(worst_disk.get("free_gb")),

        "top_app": top_app.get("name", _MISSING),
        "top_app_gb": num((top_app.get("memory_mb") or 0) / 1024, 1) if top_app else _MISSING,
        "top_app_pct": num(top_app.get("memory_pct")),

        "temp_c": num((snapshot.get("temperature") or {}).get("current_c")),
        "process_total": num(snapshot.get("process_total")),
        "predictions": "\n".join(f"- {t}" for t in assessment.get("predictions") or []) or _MISSING,
        "anomalies": "\n".join(f"- {t}" for t in assessment.get("anomalies") or []) or _MISSING,
    }


def render(kind: str, variables: dict, templates: dict | None = None) -> dict:
    """Dựng payload JSON hoàn chỉnh cho một loại tin ('alert' / 'recovered' / 'test')."""
    all_templates = templates if templates is not None else load()
    template = all_templates.get(kind)

    if not isinstance(template, dict):
        raise TemplateError(
            f"Mẫu '{kind}' không có trong config/teams-message.yaml, "
            f"hoặc không phải một object. Các mẫu đang có: {sorted(all_templates)}"
        )

    payload = _fill(template, variables)
    if not isinstance(payload, dict):  # pragma: no cover - _fill giữ nguyên kiểu
        raise TemplateError(f"Mẫu '{kind}' phải dựng ra một object JSON.")
    return payload
