"""Quyết định KHI NÀO nên làm phiền team, và gửi đi.

Phần khó của một hệ giám sát không phải là phát hiện sự cố mà là không gửi spam.
Máy dev bình thường vượt ngưỡng CPU vài chục lần mỗi ngày; báo hết thì sau 2 ngày
cả team sẽ tắt thông báo, và cảnh báo thật cũng chìm luôn.

Ba lớp chặn:
1. Xác nhận N lần đo liên tiếp — bỏ qua spike nhất thời.
2. Cooldown theo thời gian — cùng một mức thì im lặng N phút.
3. Chỉ phá cooldown khi mức LEO THANG (warning -> critical).
"""

from __future__ import annotations

from datetime import datetime

from . import message_template, state_store, teams_notifier
from .config import Settings
from .threshold_engine import LEVEL_CRITICAL, LEVEL_OK, LEVEL_WARNING

_SEVERITY = {LEVEL_OK: 0, LEVEL_WARNING: 1, LEVEL_CRITICAL: 2}


class AlertGate:
    """Giữ trạng thái giữa các vòng lặp để quyết định có gửi hay không."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.confirmed_level = LEVEL_OK      # mức đã được xác nhận là thật
        self.pending_level = LEVEL_OK        # mức đang chờ xác nhận
        self.pending_count = 0
        self.last_notified_level = LEVEL_OK  # mức của thông báo gần nhất đã gửi
        self.issue_started_at: datetime | None = None

    def observe(self, level: str) -> str | None:
        """Nạp một kết quả đo. Trả mức cần thông báo, hoặc None nếu chưa cần.

        Gọi mỗi vòng lặp (5s/lần).
        """
        confirmed = self._confirm(level)
        if confirmed is None:
            return None

        if confirmed != LEVEL_OK and self.issue_started_at is None:
            self.issue_started_at = datetime.now()

        if confirmed == LEVEL_OK:
            # Vừa hồi phục sau khi đã từng báo -> gửi tin "đã ổn" đúng 1 lần
            if self.last_notified_level != LEVEL_OK:
                self.last_notified_level = LEVEL_OK
                return LEVEL_OK
            self.issue_started_at = None
            return None

        # Chưa đủ nghiêm trọng để làm phiền ai. Dashboard vẫn hiện đầy đủ.
        if _SEVERITY[confirmed] < _SEVERITY.get(self.settings.min_alert_level, 2):
            return None

        if self._should_notify(confirmed):
            self.last_notified_level = confirmed
            return confirmed
        return None

    def _confirm(self, level: str) -> str | None:
        """Mức phải giữ nguyên `confirm_samples` lần liên tiếp mới được công nhận."""
        if level != self.pending_level:
            self.pending_level = level
            self.pending_count = 1
        else:
            self.pending_count += 1

        # Chỉ mức NGUY CẤP mới được bỏ qua bước xác nhận: lúc máy sắp treo thì chờ
        # thêm 15 giây là quá muộn. Mức "đang căng" vẫn phải giữ đủ số lần đo,
        # vì máy dev vượt ngưỡng CPU vài chục lần mỗi ngày do build/mở app —
        # báo hết những cái đó thì sau 2 ngày cả team sẽ tắt thông báo.
        urgent = level == LEVEL_CRITICAL and _SEVERITY[level] > _SEVERITY[self.confirmed_level]
        if not urgent and self.pending_count < self.settings.confirm_samples:
            return None

        self.confirmed_level = level
        return level

    def _should_notify(self, level: str) -> bool:
        """Cooldown: im lặng sau khi vừa báo, trừ khi tình hình leo thang."""
        if _SEVERITY[level] > _SEVERITY[self.last_notified_level]:
            return True  # leo thang -> báo ngay, bỏ qua cooldown

        last = state_store.last_alert()
        if not last:
            return True

        try:
            elapsed_minutes = (
                datetime.now() - datetime.fromisoformat(last["created_at"])
            ).total_seconds() / 60
        except (ValueError, KeyError, TypeError):
            return True  # không đọc được thời gian -> thà báo thừa còn hơn im lặng

        return elapsed_minutes >= self.settings.alert_cooldown_minutes

    @property
    def issue_duration_minutes(self) -> float:
        if not self.issue_started_at:
            return 0.0
        return (datetime.now() - self.issue_started_at).total_seconds() / 60


def dispatch(settings: Settings, level: str, analysis: dict, snapshot: dict,
             assessment: dict | None = None) -> dict[str, bool]:
    """Gửi thông báo đi. Lỗi Teams không được làm chết vòng lặp giám sát.

    Nội dung tin nhắn lấy từ config/teams-message.yaml — ở đây chỉ chọn xem
    dùng mẫu nào và ghi lại kết quả.
    """
    kind = "recovered" if level == LEVEL_OK else "alert"
    headline = (
        "Máy đã trở lại bình thường" if level == LEVEL_OK
        else (analysis.get("headline") or "Máy đang quá tải")
    )
    body = analysis.get("explanation") or ""
    channels = {"teams": False}

    try:
        channels["teams"] = teams_notifier.notify(
            kind, settings, snapshot, analysis, assessment or {}, level
        )
    except (teams_notifier.TeamsError, message_template.TemplateError) as exc:
        print(f"[WARN] Teams: {exc}")

    state_store.record_alert(level, headline, body, channels, snapshot)
    return channels
