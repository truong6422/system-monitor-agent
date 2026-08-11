"""Gọi Claude Code CLI ở chế độ headless (`claude -p`).

Nguyên tắc kế thừa từ daily-agent: Claude CHỈ làm phần suy luận (diễn giải số liệu
thành tiếng người). Mọi I/O — đọc /proc, ghi SQLite, gửi Teams — do Python làm,
nên deterministic và test được.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .config import LOG_DIR, Settings, ensure_dirs

_JSON_FENCE = re.compile(r"```(?:json)?\s*(\{.*?\}|\[.*?\])\s*```", re.DOTALL)

# Chỉ giữ lại log của N lần chạy gần nhất — daemon chạy 24/7, không dọn thì đầy ổ
_MAX_LOG_FILES = 200


class ClaudeError(RuntimeError):
    """Claude chạy lỗi, timeout, hoặc trả về thứ không parse được."""


@dataclass
class ClaudeResult:
    text: str
    exit_code: int
    log_path: str
    duration_seconds: float


def _write_log(prefix: str, content: str) -> Path:
    ensure_dirs()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = LOG_DIR / f"{prefix}-{stamp}.log"
    path.write_text(content, encoding="utf-8")
    _prune_logs()
    return path


def _prune_logs() -> None:
    """Xoá log cũ nhất khi vượt hạn mức. Lỗi dọn dẹp không được làm hỏng job."""
    try:
        logs = sorted(LOG_DIR.glob("*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
        for stale in logs[_MAX_LOG_FILES:]:
            stale.unlink(missing_ok=True)
    except OSError:
        pass


def run_prompt(prompt: str, settings: Settings, log_prefix: str = "claude") -> ClaudeResult:
    """Chạy `claude -p` với timeout cứng. Timeout = kill cả cây tiến trình con."""
    cmd = [settings.claude_bin, "-p", prompt, "--output-format", "json"]
    started = datetime.now()

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=settings.claude_timeout,
            check=False,
            start_new_session=True,  # để timeout kill được cả process group
        )
    except subprocess.TimeoutExpired as exc:
        log = _write_log(f"{log_prefix}-timeout", f"PROMPT:\n{prompt}\n\nSTDOUT:\n{exc.stdout or ''}")
        raise ClaudeError(f"Claude quá {settings.claude_timeout}s không xong. Log: {log}") from exc
    except FileNotFoundError as exc:
        raise ClaudeError(
            f"Không tìm thấy lệnh '{settings.claude_bin}'. Kiểm tra CLAUDE_BIN trong .env"
        ) from exc

    duration = (datetime.now() - started).total_seconds()
    log_path = _write_log(
        log_prefix,
        f"EXIT: {proc.returncode}\nDURATION: {duration:.1f}s\n"
        f"\n--- PROMPT ---\n{prompt}\n\n--- STDOUT ---\n{proc.stdout}\n\n--- STDERR ---\n{proc.stderr}",
    )

    if proc.returncode != 0:
        raise ClaudeError(
            f"Claude thoát với mã {proc.returncode}. Log: {log_path}\n{proc.stderr[:300]}"
        )

    return ClaudeResult(
        text=_extract_result_text(proc.stdout),
        exit_code=proc.returncode,
        log_path=str(log_path),
        duration_seconds=duration,
    )


def _extract_result_text(stdout: str) -> str:
    """`--output-format json` trả object có field `result`. Có fallback nếu CLI đổi."""
    stdout = stdout.strip()
    if not stdout:
        raise ClaudeError("Claude không trả về gì cả.")

    try:
        payload = json.loads(stdout)
    except json.JSONDecodeError:
        return stdout  # CLI đổi định dạng -> dùng raw, vẫn hơn là crash

    if isinstance(payload, dict):
        if payload.get("is_error"):
            raise ClaudeError(f"Claude báo lỗi: {str(payload.get('result'))[:300]}")
        result = payload.get("result")
        if isinstance(result, str):
            return result.strip()
    return stdout


def extract_json(text: str) -> dict | list:
    """Bóc JSON từ output của Claude (có thể bọc trong ```json fences)."""
    text = text.strip()
    fenced = _JSON_FENCE.search(text)
    candidate = fenced.group(1) if fenced else text

    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        pass

    for opener, closer in (("{", "}"), ("[", "]")):
        start, end = text.find(opener), text.rfind(closer)
        if start != -1 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                continue

    raise ClaudeError(f"Không parse được JSON từ output của Claude:\n{text[:300]}")
