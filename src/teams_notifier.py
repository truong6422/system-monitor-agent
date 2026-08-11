"""Gửi tin nhắn lên Microsoft Teams.

Office 365 Connectors (Incoming Webhook kiểu cũ) đã bị Microsoft gỡ hẳn 5/2026.
Thay thế: Teams > channel > ⋯ > Workflows > "Post to a channel when a webhook
request is received". URL dạng https://prod-XX.<region>.logic.azure.com/...
hoặc https://<...>.powerplatform.com/... với flow tự dựng.

File này CHỈ lo việc gửi. Nội dung và cấu trúc payload nằm hoàn toàn trong
config/teams-message.yaml — muốn đổi tin nhắn thì sửa file đó, không sửa code.
"""

from __future__ import annotations

import httpx

from . import message_template
from .config import Settings


class TeamsError(RuntimeError):
    """Không gửi được tin nhắn Teams."""


def _escape_for_card(text: str) -> str:
    """Làm sạch một chuỗi để nhét được vào giữa khối JSON của Adaptive Card.

    Lý do: flow Power Automate dán sẵn một khối JSON rồi GHÉP CHUỖI giá trị của ta
    vào giữa. Nó không tự escape gì cả, nên bất kỳ ký tự nào có ý nghĩa đặc biệt
    trong JSON đều làm vỡ cả khối và Teams không hiện gì.

    Ba thứ phải xử lý, đúng thứ tự này:
      1. Dấu chéo ngược — phải nhân đôi trước, không thì bước 3 bị nhân đôi lây.
      2. Dấu ngoặc kép — Claude hay viết kiểu 'nhấn "Ctrl+Shift+Esc"', đủ để vỡ JSON.
      3. Xuống dòng — gửi dạng hai ký tự `\\n` để JSON nhận thành escape hợp lệ.
    """
    return (
        text.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r\n", "\n")
        .replace("\n", "\\n")
    )


def _escape_payload(payload: dict) -> dict:
    return {
        key: _escape_for_card(value) if isinstance(value, str) else value
        for key, value in payload.items()
    }


def send_payload(settings: Settings, payload: dict) -> bool:
    """Gửi thẳng một payload JSON. Trả False nếu đang DRY_RUN hoặc thiếu webhook."""
    if settings.teams_escape_newlines:
        payload = _escape_payload(payload)

    if settings.dry_run:
        print("[DRY_RUN] Không gửi Teams. Payload sẽ gửi:")
        for key, value in payload.items():
            print(f"  {key}: {value}")
        return False

    if not settings.teams_webhook_url:
        print("[WARN] Chưa có TEAMS_WEBHOOK_URL — bỏ qua thông báo Teams.")
        return False

    try:
        resp = httpx.post(settings.teams_webhook_url, json=payload, timeout=30.0)
    except httpx.HTTPError as exc:
        raise TeamsError(f"Không gửi được Teams: {exc}") from exc

    # Power Automate trả 202 Accepted (chạy bất đồng bộ), connector cũ trả 200.
    if resp.status_code >= 400:
        hint = ""
        if resp.status_code in (401, 403):
            hint = " — URL Workflow có thể đã hết hạn, tạo lại trong Teams."
        elif resp.status_code == 404:
            hint = " — Workflow không tồn tại hoặc đã bị xoá."
        elif resp.status_code == 400:
            hint = (" — flow từ chối payload. Kiểm tra xem các trường trong "
                    "config/teams-message.yaml có khớp với flow không.")
        raise TeamsError(f"Teams trả {resp.status_code}{hint}: {resp.text[:200]}")
    return True


def build(kind: str, snapshot: dict, analysis: dict, assessment: dict,
          settings: Settings, level: str) -> dict:
    """Dựng payload từ mẫu, chưa gửi. Dùng cho cả lệnh xem trước."""
    variables = message_template.build_variables(
        snapshot, analysis, assessment, settings, level
    )
    return message_template.render(kind, variables)


def notify(kind: str, settings: Settings, snapshot: dict, analysis: dict,
           assessment: dict, level: str) -> bool:
    """Dựng tin theo mẫu rồi gửi."""
    return send_payload(settings, build(kind, snapshot, analysis, assessment, settings, level))
