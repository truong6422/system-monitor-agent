"""Vòng lặp giám sát chính.

Nhịp chạy (mặc định):
- Mỗi 2 giây : khi bạn đang mở dashboard — số liệu chạy gần như thời gian thực.
- Mỗi 15 giây: khi không ai xem — đủ để bắt sự cố mà không hao pin, không phình DB.
- Mỗi 30 phút: nhờ Claude viết lại thành tiếng người cho dashboard.
- Khi đổi mức: gọi Claude ngay, không đợi hết 30 phút.
- Mỗi 6 giờ  : dọn dữ liệu cũ.

Máy đang quá tải thì luôn giữ nhịp nhanh dù không ai nhìn.

Claude không bao giờ nằm trên đường đi bắt buộc: mất mạng thì dashboard vẫn cập
nhật số liệu và cảnh báo vẫn bắn, chỉ thiếu phần diễn giải trau chuốt.
"""

from __future__ import annotations

import signal
import time
from datetime import datetime, timedelta

from . import (
    baseline_store,
    claude_analyzer,
    notifier,
    state_store,
    threshold_engine,
    viewer_presence,
)
from .collectors import process_grouper, system_metrics
from .config import Settings, Thresholds
from .threshold_engine import LEVEL_CRITICAL, LEVEL_OK

_PRUNE_EVERY_HOURS = 6


class MonitorDaemon:
    """Giữ trạng thái giữa các vòng lặp (mức đã xác nhận, thời điểm gọi Claude cuối)."""

    def __init__(self, settings: Settings, thresholds: Thresholds) -> None:
        self.settings = settings
        self.thresholds = thresholds
        self.gate = notifier.AlertGate(settings)
        self.last_analysis_at: datetime | None = None
        self.last_prune_at = datetime.now()
        self.last_level = LEVEL_OK
        self.running = False

    def current_interval(self) -> int:
        """Nhịp đo cho vòng tới: nhanh khi có người xem, thưa khi không.

        Máy đang quá tải thì luôn đo nhanh dù không ai nhìn — đó đúng là lúc cần
        số liệu dày để dựng lại diễn biến sau này.
        """
        if self.last_level == LEVEL_CRITICAL:
            return self.settings.sample_interval_active
        if viewer_presence.is_being_watched(self.settings.viewer_window_seconds):
            return self.settings.sample_interval_active
        return self.settings.sample_interval_idle

    def _should_analyse(self, level: str) -> bool:
        """Gọi Claude khi: đổi mức, hoặc đã quá hạn định kỳ, hoặc lần đầu chạy."""
        if level != self.last_level:
            return True
        if self.last_analysis_at is None:
            return True
        due = self.last_analysis_at + timedelta(minutes=self.settings.analyze_interval_minutes)
        return datetime.now() >= due

    def tick(self) -> dict:
        """Chạy đúng 1 vòng. Tách riêng để lệnh `once` và test dùng lại được."""
        snapshot = system_metrics.collect(
            top_n=int(self.thresholds.num("process.top_n", 8)),
            min_memory_mb=self.thresholds.num("process.min_memory_mb", 50),
        )
        assessment = threshold_engine.evaluate(snapshot, self.thresholds)

        # Ghi lịch sử TRƯỚC khi phân tích: baseline và dự báo của vòng sau cần mẫu này
        try:
            baseline_store.record(snapshot)
        except Exception as exc:  # noqa: BLE001 - lỗi ghi lịch sử không được dừng giám sát
            print(f"[WARN] Không ghi được lịch sử: {exc}")

        # Ghi số liệu NGAY, trước khi hỏi Claude. Claude mất 15-20 giây; nếu đợi
        # nó xong mới ghi thì suốt quãng đó dashboard tưởng daemon chết, và lần
        # khởi động nào cũng có một khoảng trắng như vậy.
        state_store.save_state(snapshot, assessment.to_dict())

        analysis = None
        if self._should_analyse(assessment.level):
            analysis = claude_analyzer.analyse(snapshot, assessment, self.settings)
            self.last_analysis_at = datetime.now()
            state_store.save_state(snapshot, assessment.to_dict(), analysis)

        self.last_level = assessment.level

        # Quyết định có làm phiền team hay không
        notify_level = self.gate.observe(assessment.level)
        if notify_level is not None:
            # Cần có nội dung để gửi: nếu vòng này không gọi Claude thì lấy bản lưu gần nhất
            payload = analysis or state_store.get_state().get("analysis") or {}
            channels = notifier.dispatch(
                self.settings, notify_level, payload, snapshot, assessment.to_dict()
            )
            print(f"[ALERT] {notify_level}: {payload.get('headline', '')} -> {channels}")

        return {"snapshot": snapshot, "assessment": assessment, "analysis": analysis}

    def _maybe_prune(self) -> None:
        if datetime.now() - self.last_prune_at < timedelta(hours=_PRUNE_EVERY_HOURS):
            return
        self.last_prune_at = datetime.now()
        try:
            days = int(self.thresholds.num("baseline.retention_days", 7))
            removed = baseline_store.prune(days)
            state_store.prune_alerts(30)
            print(f"[INFO] Đã dọn {removed} mẫu cũ hơn {days} ngày.")
        except Exception as exc:  # noqa: BLE001
            print(f"[WARN] Dọn dữ liệu lỗi: {exc}")

    def run(self) -> None:
        """Chạy mãi tới khi nhận SIGTERM/SIGINT."""
        baseline_store.init_db()
        state_store.init_db()

        # Mồi bộ đếm CPU, không thì vòng đo đầu tiên báo mọi app 0% CPU
        process_grouper.prime_cpu_counters()

        self.running = True
        self._install_signal_handlers()

        print(
            f"[INFO] Bắt đầu giám sát {self.settings.machine_label} "
            f"— đo mỗi {self.settings.sample_interval_active}s khi bạn mở dashboard, "
            f"mỗi {self.settings.sample_interval_idle}s khi không ai xem, "
            f"Claude phân tích mỗi {self.settings.analyze_interval_minutes} phút. "
            f"Dashboard: {self.settings.dashboard_url}"
        )
        if self.settings.dry_run:
            print("[INFO] DRY_RUN=1 — sẽ KHÔNG gửi Teams, chỉ in ra màn hình.")

        while self.running:
            started = time.monotonic()
            try:
                self.tick()
                self._maybe_prune()
            except Exception as exc:  # noqa: BLE001 - daemon phải sống sót mọi lỗi
                print(f"[ERROR] Vòng lặp lỗi: {exc}")

            # Trừ đi thời gian đã xử lý để nhịp đo đều đặn, không trôi dần
            time.sleep(max(0.5, self.current_interval() - (time.monotonic() - started)))

        print("[INFO] Đã dừng giám sát.")

    def _install_signal_handlers(self) -> None:
        """Dừng êm khi systemd gửi SIGTERM, để không mất dữ liệu đang ghi."""

        def _stop(signum, _frame):  # noqa: ANN001
            print(f"\n[INFO] Nhận tín hiệu {signum}, đang dừng...")
            self.running = False

        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, _stop)
