"""Nạp cấu hình từ .env và config/thresholds.yaml. Fail loud khi sai định dạng."""

from __future__ import annotations

import os
import socket
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
LOG_DIR = DATA_DIR / "logs"
DB_PATH = DATA_DIR / "system-monitor.db"
# File rỗng, chỉ dùng thời điểm sửa đổi làm tín hiệu "có người đang mở dashboard".
# Rẻ hơn ghi vào SQLite: web chạm file này liên tục, daemon chỉ đọc mtime.
VIEWER_PING_PATH = DATA_DIR / "viewer-ping"
THRESHOLDS_PATH = PROJECT_ROOT / "config" / "thresholds.yaml"

load_dotenv(PROJECT_ROOT / ".env")


class ConfigError(RuntimeError):
    """Cấu hình thiếu hoặc sai định dạng."""


def _env(key: str, default: str = "") -> str:
    return os.environ.get(key, default).strip()


def _env_bool(key: str, default: bool) -> bool:
    raw = _env(key)
    return default if not raw else raw.lower() in {"1", "true", "yes", "on"}


def _env_int(key: str, default: int) -> int:
    raw = _env(key)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigError(f"{key} phải là số nguyên, đang là '{raw}'") from exc


@dataclass
class Settings:
    """Toàn bộ cấu hình runtime. Đọc 1 lần lúc khởi động."""

    dry_run: bool = field(default_factory=lambda: _env_bool("DRY_RUN", True))

    teams_webhook_url: str = field(default_factory=lambda: _env("TEAMS_WEBHOOK_URL"))
    # Flow Power Automate chèn giá trị vào giữa một khối JSON Adaptive Card dán sẵn.
    # Xuống dòng thật làm vỡ khối JSON đó, nên mặc định escape thành `\n`.
    # Đặt 0 nếu flow của bạn nhận text thô (ví dụ gửi thẳng vào chat, không qua card).
    teams_escape_newlines: bool = field(
        default_factory=lambda: _env_bool("TEAMS_ESCAPE_NEWLINES", True)
    )
    machine_label: str = field(
        default_factory=lambda: _env("MACHINE_LABEL") or socket.gethostname()
    )

    # Hai nhịp đo: nhanh khi có người đang mở dashboard, thưa khi không ai xem.
    # Không ai nhìn thì đo mỗi 2 giây chỉ tổ hao pin và ghi đầy ổ.
    sample_interval_active: int = field(
        default_factory=lambda: _env_int("SAMPLE_INTERVAL_ACTIVE_SECONDS", 2)
    )
    sample_interval_idle: int = field(
        default_factory=lambda: _env_int(
            # Giữ tên biến cũ làm giá trị lùi để cấu hình cũ không gãy
            "SAMPLE_INTERVAL_IDLE_SECONDS", _env_int("SAMPLE_INTERVAL_SECONDS", 15)
        )
    )
    # Sau ngần này giây không thấy dashboard hỏi han thì coi như không ai xem nữa
    viewer_window_seconds: int = field(
        default_factory=lambda: _env_int("VIEWER_ACTIVE_WINDOW_SECONDS", 20)
    )
    analyze_interval_minutes: int = field(
        default_factory=lambda: _env_int("ANALYZE_INTERVAL_MINUTES", 30)
    )
    alert_cooldown_minutes: int = field(
        default_factory=lambda: _env_int("ALERT_COOLDOWN_MINUTES", 15)
    )
    confirm_samples: int = field(default_factory=lambda: _env_int("CONFIRM_SAMPLES", 3))

    # Mức thấp nhất đáng ghi thành cảnh báo. Mặc định chỉ tính khi QUÁ TẢI:
    # mức "đang căng" xảy ra vài chục lần mỗi ngày trên máy dev (mở IDE, chạy build)
    # nên ghi hết thì thành nhiễu, và cảnh báo thật cũng chìm theo.
    #
    # Dưới ngưỡng này thì không gửi Teams, không ghi vào lịch sử, không hiện trong
    # mục "Cảnh báo gần đây". Tình trạng hiện tại vẫn hiển thị đầy đủ ở phần trên
    # dashboard — đó là chỗ để xem máy đang thế nào, khác với danh sách sự cố.
    min_alert_level: str = field(
        default_factory=lambda: (_env("MIN_ALERT_LEVEL", "critical") or "critical").lower()
    )

    dashboard_host: str = field(default_factory=lambda: _env("DASHBOARD_HOST", "127.0.0.1"))
    dashboard_port: int = field(default_factory=lambda: _env_int("DASHBOARD_PORT", 8770))

    claude_bin: str = field(default_factory=lambda: _env("CLAUDE_BIN", "claude"))
    claude_timeout: int = field(default_factory=lambda: _env_int("CLAUDE_TIMEOUT_SECONDS", 180))
    claude_fallback: bool = field(
        default_factory=lambda: _env_bool("CLAUDE_FALLBACK_ENABLED", True)
    )

    @property
    def dashboard_url(self) -> str:
        return f"http://{self.dashboard_host}:{self.dashboard_port}"


@dataclass
class Thresholds:
    """Ngưỡng đọc từ thresholds.yaml, truy cập bằng đường dẫn có dấu chấm."""

    raw: dict[str, Any]

    def get(self, path: str, default: Any = None) -> Any:
        """`t.get("memory.warning")` -> 82. Thiếu key thì trả default, không nổ."""
        node: Any = self.raw
        for part in path.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def num(self, path: str, default: float) -> float:
        value = self.get(path, default)
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    def flag(self, path: str, default: bool = True) -> bool:
        value = self.get(path, default)
        return bool(value) if isinstance(value, bool) else default


def load_thresholds(path: Path | None = None) -> Thresholds:
    """Đọc thresholds.yaml. Thiếu file thì chạy với mặc định trong code."""
    cfg_path = path or THRESHOLDS_PATH
    if not cfg_path.exists():
        print(f"[WARN] Không thấy {cfg_path} — dùng ngưỡng mặc định.")
        return Thresholds(raw={})

    try:
        raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"{cfg_path} không phải YAML hợp lệ: {exc}") from exc

    if not isinstance(raw, dict):
        raise ConfigError(f"{cfg_path} phải là một object YAML ở cấp cao nhất.")
    return Thresholds(raw=raw)


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)


settings = Settings()
thresholds = load_thresholds()
