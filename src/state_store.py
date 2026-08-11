"""Lưu trạng thái hiện tại và lịch sử cảnh báo.

Dùng chung file SQLite với baseline_store (khác bảng). WAL bắt buộc vì daemon
và web dashboard là 2 tiến trình ghi/đọc cùng lúc.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from .db import connect as _connect, init_db  # noqa: F401 - tái xuất


def save_state(snapshot: dict, assessment: dict, analysis: dict | None = None) -> None:
    """Ghi đè trạng thái hiện tại.

    analysis=None nghĩa là vòng lặp này không gọi Claude — giữ nguyên bản phân
    tích cũ thay vì xoá trắng, để dashboard luôn có chữ để hiển thị.
    """
    now = datetime.now().isoformat(timespec="seconds")
    with _connect() as conn:
        if analysis is None:
            conn.execute(
                "INSERT INTO current_state (id, snapshot_json, assessment_json, updated_at)"
                " VALUES (1, ?, ?, ?)"
                " ON CONFLICT(id) DO UPDATE SET snapshot_json=excluded.snapshot_json,"
                " assessment_json=excluded.assessment_json, updated_at=excluded.updated_at",
                (json.dumps(snapshot, ensure_ascii=False),
                 json.dumps(assessment, ensure_ascii=False), now),
            )
        else:
            conn.execute(
                "INSERT INTO current_state (id, snapshot_json, assessment_json, analysis_json,"
                " analysed_at, updated_at) VALUES (1, ?, ?, ?, ?, ?)"
                " ON CONFLICT(id) DO UPDATE SET snapshot_json=excluded.snapshot_json,"
                " assessment_json=excluded.assessment_json, analysis_json=excluded.analysis_json,"
                " analysed_at=excluded.analysed_at, updated_at=excluded.updated_at",
                (json.dumps(snapshot, ensure_ascii=False),
                 json.dumps(assessment, ensure_ascii=False),
                 json.dumps(analysis, ensure_ascii=False), now, now),
            )


def get_state() -> dict[str, Any]:
    """Trạng thái hiện tại cho dashboard. Chưa có dữ liệu -> dict rỗng có cấu trúc."""
    with _connect() as conn:
        row = conn.execute("SELECT * FROM current_state WHERE id = 1").fetchone()

    if not row:
        return {"snapshot": {}, "assessment": {}, "analysis": {},
                "analysed_at": None, "updated_at": None}

    return {
        "snapshot": _load_json(row["snapshot_json"]),
        "assessment": _load_json(row["assessment_json"]),
        "analysis": _load_json(row["analysis_json"]),
        "analysed_at": row["analysed_at"],
        "updated_at": row["updated_at"],
    }


def _load_json(raw: str | None) -> dict:
    """JSON hỏng không được làm chết dashboard."""
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def record_alert(level: str, headline: str, body: str, channels: dict[str, bool],
                 snapshot: dict) -> int:
    with _connect() as conn:
        cursor = conn.execute(
            "INSERT INTO alerts (created_at, level, headline, body, channels_json, snapshot_json)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                datetime.now().isoformat(timespec="seconds"),
                level,
                headline,
                body,
                json.dumps(channels, ensure_ascii=False),
                json.dumps(_alert_digest(snapshot), ensure_ascii=False),
            ),
        )
        return int(cursor.lastrowid or 0)


def _alert_digest(snapshot: dict) -> dict:
    """Chỉ giữ vài số chính — lưu cả snapshot cho mỗi cảnh báo là phí chỗ."""
    return {
        "cpu_pct": snapshot.get("cpu", {}).get("percent"),
        "memory_pct": snapshot.get("memory", {}).get("percent"),
        "memory_available_gb": snapshot.get("memory", {}).get("available_gb"),
        "top_app": (snapshot.get("top_apps") or [{}])[0].get("name"),
    }


def last_alert(level: str | None = None) -> dict | None:
    """Cảnh báo gần nhất, dùng để tính cooldown."""
    query = "SELECT * FROM alerts"
    params: tuple = ()
    if level:
        query += " WHERE level = ?"
        params = (level,)
    query += " ORDER BY created_at DESC LIMIT 1"

    with _connect() as conn:
        row = conn.execute(query, params).fetchone()
    return dict(row) if row else None


_SEVERITY = {"ok": 0, "warning": 1, "critical": 2}


def recent_alerts(limit: int = 20, min_level: str | None = None) -> list[dict]:
    """Lịch sử cảnh báo, lọc bỏ mức nhẹ hơn `min_level` cho đỡ rác.

    Lọc ở đây chứ không chỉ dựa vào lúc ghi, vì các bản ghi cũ (từ trước khi đổi
    ngưỡng) vẫn nằm trong cơ sở dữ liệu.
    """
    threshold = _SEVERITY.get(min_level or "ok", 0)
    # Luôn giữ mức "ok" — đó là tin "máy đã trở lại bình thường", nó đóng lại câu
    # chuyện của một sự cố nên bỏ đi thì lịch sử chỉ còn một nửa.
    keep = [level for level, rank in _SEVERITY.items() if rank >= threshold or level == "ok"]
    placeholders = ",".join("?" * len(keep))

    with _connect() as conn:
        rows = conn.execute(
            f"SELECT * FROM alerts WHERE level IN ({placeholders})"
            f" ORDER BY created_at DESC LIMIT ?",
            (*keep, limit),
        ).fetchall()

    alerts = []
    for row in rows:
        item = dict(row)
        item["channels"] = _load_json(item.pop("channels_json", "{}"))
        item["digest"] = _load_json(item.pop("snapshot_json", "{}"))
        alerts.append(item)
    return alerts


def clear_alerts() -> int:
    """Xoá sạch lịch sử cảnh báo. Trả số dòng đã xoá.

    Dùng khi muốn thử lại từ đầu: cooldown tính theo cảnh báo gần nhất, nên còn
    bản ghi cũ thì lần thử tiếp theo sẽ bị im lặng đúng như thiết kế.
    """
    with _connect() as conn:
        return conn.execute("DELETE FROM alerts").rowcount


def prune_alerts(retention_days: int = 30) -> int:
    cutoff = (datetime.now() - timedelta(days=retention_days)).isoformat(timespec="seconds")
    with _connect() as conn:
        return conn.execute("DELETE FROM alerts WHERE created_at < ?", (cutoff,)).rowcount
