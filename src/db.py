"""Kết nối SQLite và định nghĩa bảng — dùng chung cho mọi store.

Gộp về một chỗ vì baseline_store và state_store ghi cùng một file: nếu mỗi bên
tự mở kết nối theo cách riêng thì sớm muộn cũng lệch cấu hình (một bên bật WAL,
một bên không) và sinh lỗi khoá cơ sở dữ liệu rất khó lần.

WAL là bắt buộc: daemon giám sát và web dashboard là 2 tiến trình chạy song song.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import Iterator

from .config import DB_PATH, ensure_dirs

SCHEMA = """
-- Lịch sử số liệu toàn máy, dùng để tính mức bình thường và vẽ xu hướng
CREATE TABLE IF NOT EXISTS samples (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    recorded_at  TEXT NOT NULL,          -- ISO datetime
    hour_of_day  INTEGER NOT NULL,       -- 0..23, để so cùng khung giờ
    cpu_percent  REAL NOT NULL,
    memory_pct   REAL NOT NULL,
    swap_pct     REAL NOT NULL,
    disk_pct     REAL NOT NULL,          -- ổ đầy nhất
    load_ratio   REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_samples_time ON samples(recorded_at);
CREATE INDEX IF NOT EXISTS idx_samples_hour ON samples(hour_of_day);

-- Lịch sử mức tiêu thụ của từng ứng dụng
CREATE TABLE IF NOT EXISTS app_samples (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    recorded_at  TEXT NOT NULL,
    app_name     TEXT NOT NULL,
    memory_mb    REAL NOT NULL,
    cpu_percent  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_app_samples ON app_samples(app_name, recorded_at);

-- Chỉ giữ 1 dòng duy nhất (id=1): ảnh chụp mới nhất để dashboard đọc
CREATE TABLE IF NOT EXISTS current_state (
    id              INTEGER PRIMARY KEY CHECK (id = 1),
    snapshot_json   TEXT NOT NULL DEFAULT '{}',
    assessment_json TEXT NOT NULL DEFAULT '{}',
    analysis_json   TEXT NOT NULL DEFAULT '{}',
    analysed_at     TEXT,                -- lần cuối Claude phân tích
    updated_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS alerts (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at    TEXT NOT NULL,
    level         TEXT NOT NULL,          -- warning | critical
    headline      TEXT NOT NULL DEFAULT '',
    body          TEXT NOT NULL DEFAULT '',
    channels_json TEXT NOT NULL DEFAULT '{}',  -- kênh nào gửi thành công
    snapshot_json TEXT NOT NULL DEFAULT '{}'   -- vài số liệu tại thời điểm cảnh báo
);
CREATE INDEX IF NOT EXISTS idx_alerts_time ON alerts(created_at DESC);
"""


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """Mở kết nối có WAL, tự commit khi thoát khối, luôn đóng."""
    ensure_dirs()
    conn = sqlite3.connect(DB_PATH, timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    """Tạo mọi bảng nếu chưa có. Gọi được nhiều lần, không sao."""
    with connect() as conn:
        conn.executescript(SCHEMA)
