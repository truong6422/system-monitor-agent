"""Dòng lệnh của system-monitor-agent.

    .venv/bin/python -m src.cli watch        # chạy giám sát liên tục (dùng cho systemd)
    .venv/bin/python -m src.cli once         # đo 1 lần, in ra màn hình
    .venv/bin/python -m src.cli analyze      # đo 1 lần + gọi Claude giải thích
    .venv/bin/python -m src.cli serve        # chạy dashboard web
    .venv/bin/python -m src.cli teams-test   # gửi thử lên Teams (số liệu thật)
    .venv/bin/python -m src.cli teams-preview # xem trước JSON sẽ gửi
    .venv/bin/python -m src.cli alerts       # xem lịch sử cảnh báo
    .venv/bin/python -m src.cli stress       # làm máy căng thật để thử cảnh báo
"""

from __future__ import annotations

import argparse
import json
import sys
import time

from . import (
    baseline_store,
    claude_analyzer,
    message_template,
    state_store,
    teams_notifier,
    terminal_report,
    threshold_engine,
)
from .collectors import process_grouper, system_metrics
from .config import settings, thresholds
from .monitor_daemon import MonitorDaemon


def _measure() -> tuple[dict, object]:
    """Mồi bộ đếm CPU, chờ 1 giây rồi đo. Cần 2 mốc thời gian để tính % CPU."""
    process_grouper.prime_cpu_counters()
    time.sleep(1)

    snapshot = system_metrics.collect(
        top_n=int(thresholds.num("process.top_n", 8)),
        min_memory_mb=thresholds.num("process.min_memory_mb", 50),
    )
    return snapshot, threshold_engine.evaluate(snapshot, thresholds)


def cmd_once(_args: argparse.Namespace) -> int:
    """Đo 1 lần và in bảng tóm tắt — không gọi Claude, chạy tức thì."""
    baseline_store.init_db()
    snapshot, assessment = _measure()
    terminal_report.print_snapshot(snapshot, assessment)
    return 0


def cmd_analyze(_args: argparse.Namespace) -> int:
    """Đo 1 lần rồi nhờ Claude giải thích — dùng để kiểm tra chất lượng phân tích."""
    baseline_store.init_db()
    state_store.init_db()

    snapshot, assessment = _measure()
    terminal_report.print_snapshot(snapshot, assessment)

    print("  Đang hỏi Claude...\n")
    analysis = claude_analyzer.analyse(snapshot, assessment, settings)

    baseline_store.record(snapshot)
    state_store.save_state(snapshot, assessment.to_dict(), analysis)
    terminal_report.print_analysis(analysis)
    return 0


def cmd_watch(_args: argparse.Namespace) -> int:
    MonitorDaemon(settings, thresholds).run()
    return 0


def cmd_serve(_args: argparse.Namespace) -> int:
    import uvicorn

    print(f"[INFO] Dashboard tại {settings.dashboard_url}")
    uvicorn.run(
        "src.web.app:app",
        host=settings.dashboard_host,
        port=settings.dashboard_port,
        log_level="warning",
    )
    return 0


def _message_context(kind: str) -> tuple[dict, dict, dict, str]:
    """Số liệu thật hiện tại để đổ vào mẫu tin nhắn.

    Ưu tiên bản daemon vừa ghi; daemon chưa chạy thì tự đo tại chỗ.
    """
    state = state_store.get_state()
    snapshot = state.get("snapshot")
    assessment = state.get("assessment") or {}
    analysis = state.get("analysis") or {}

    if not snapshot:
        snapshot, evaluated = _measure()
        assessment = evaluated.to_dict()

    level = "ok" if kind != "alert" else (assessment.get("level") or "warning")
    return snapshot, analysis, assessment, level


def cmd_teams_preview(args: argparse.Namespace) -> int:
    """In ra đúng khối JSON sẽ gửi, không gửi đi đâu cả."""
    state_store.init_db()
    snapshot, analysis, assessment, level = _message_context(args.kind)

    try:
        payload = teams_notifier.build(
            args.kind, snapshot, analysis, assessment, settings, level
        )
    except message_template.TemplateError as exc:
        print(f"[LỖI] {exc}")
        return 1

    print(f"\n  Mẫu '{args.kind}' trong config/teams-message.yaml sẽ gửi khối JSON này:\n")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    print("\n  Sửa nội dung hoặc thêm/bớt trường trong config/teams-message.yaml.\n")
    return 0


def cmd_teams_test(args: argparse.Namespace) -> int:
    """Gửi thử lên Teams bằng số liệu thật của máy lúc này."""
    if not settings.teams_webhook_url:
        print("[LỖI] Chưa điền TEAMS_WEBHOOK_URL trong .env")
        return 1
    if settings.dry_run:
        print("[LƯU Ý] DRY_RUN=1 nên chỉ in ra, không gửi thật. "
              "Đặt DRY_RUN=0 trong .env để gửi thử.")

    state_store.init_db()
    snapshot, analysis, assessment, level = _message_context(args.kind)

    try:
        payload = teams_notifier.build(
            args.kind, snapshot, analysis, assessment, settings, level
        )
        print(f"\n  Đang gửi mẫu '{args.kind}':\n")
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        sent = teams_notifier.send_payload(settings, payload)
    except (teams_notifier.TeamsError, message_template.TemplateError) as exc:
        print(f"\n[LỖI] {exc}")
        return 1

    print("\n[OK] Đã gửi, kiểm tra Teams." if sent
          else "\n[BỎ QUA] Không gửi (DRY_RUN hoặc thiếu webhook).")
    return 0


def cmd_alerts(args: argparse.Namespace) -> int:
    state_store.init_db()

    if args.clear:
        removed = state_store.clear_alerts()
        print(f"Đã xoá {removed} cảnh báo cũ. Lần quá tải tới sẽ báo ngay, "
              f"không phải chờ hết thời gian im lặng.")
        return 0

    min_level = None if args.all else settings.min_alert_level
    terminal_report.print_alerts(state_store.recent_alerts(args.limit, min_level))
    return 0


def cmd_stress(args: argparse.Namespace) -> int:
    """Làm máy căng thật để thử xem cảnh báo có tới Teams không.

    Cần daemon `watch` đang chạy song song thì mới có cái gì đó phát hiện ra tải.
    """
    import psutil

    from . import stress_tester

    plan = stress_tester.plan_for(args.level, args.duration, system_metrics.cpu_core_count())
    memory = psutil.virtual_memory()

    print(f"\n  Sắp tạo tải mức '{args.level}' trong {args.duration} giây:")
    print(f"    RAM   {memory.percent:.0f}%  →  khoảng {plan.target_memory_pct:.0f}%")
    print(f"    CPU   {plan.cpu_workers} tiến trình quay hết công suất")
    print("\n  Máy sẽ chậm hẳn trong lúc chạy. Ctrl+C để dừng bất cứ lúc nào.")
    print("  Lưu lại việc đang làm trước khi tiếp tục.\n")

    if not args.yes:
        try:
            if input("  Gõ 'co' để bắt đầu: ").strip().lower() not in {"co", "có", "y", "yes"}:
                print("  Đã huỷ.")
                return 0
        except (EOFError, KeyboardInterrupt):
            print("\n  Đã huỷ.")
            return 0

    def progress(remaining: int, mem_pct: float, cpu_pct: float) -> None:
        print(f"\r  còn {remaining:>3}s · RAM {mem_pct:>5.1f}% · CPU {cpu_pct:>5.1f}%   ",
              end="", flush=True)

    print()
    try:
        note = stress_tester.run(plan, on_progress=progress)
    except KeyboardInterrupt:
        print("\n\n  Đã dừng, RAM được thả ngay.")
        return 0

    print(f"\n\n  Xong — {note}.")
    print("  Kiểm tra: thông báo trên Teams, và lịch sử bằng lệnh `alerts`.\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="system-monitor-agent",
        description="Giám sát máy và để Claude giải thích bằng tiếng người.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("once", help="đo 1 lần, in ra màn hình").set_defaults(func=cmd_once)
    subparsers.add_parser("analyze", help="đo 1 lần + Claude giải thích").set_defaults(
        func=cmd_analyze
    )
    subparsers.add_parser("watch", help="giám sát liên tục").set_defaults(func=cmd_watch)
    subparsers.add_parser("serve", help="chạy dashboard web").set_defaults(func=cmd_serve)
    for name, help_text, func in (
        ("teams-test", "gửi thử lên Teams bằng số liệu thật", cmd_teams_test),
        ("teams-preview", "xem trước JSON sẽ gửi, không gửi đi", cmd_teams_preview),
    ):
        sub = subparsers.add_parser(name, help=help_text)
        sub.add_argument("--kind", choices=["alert", "recovered", "test"], default="test",
                         help="dùng mẫu nào trong config/teams-message.yaml")
        sub.set_defaults(func=func)

    alerts_parser = subparsers.add_parser("alerts", help="lịch sử cảnh báo")
    alerts_parser.add_argument("--limit", type=int, default=20)
    alerts_parser.add_argument("--all", action="store_true",
                               help="xem cả những mức dưới ngưỡng thông báo")
    alerts_parser.add_argument("--clear", action="store_true",
                               help="xoá sạch lịch sử để thử lại từ đầu")
    alerts_parser.set_defaults(func=cmd_alerts)

    stress_parser = subparsers.add_parser(
        "stress", help="làm máy căng thật để thử cảnh báo (cần `watch` đang chạy)"
    )
    stress_parser.add_argument("--level", choices=["warning", "critical"], default="warning",
                               help="mức cảnh báo muốn thử")
    stress_parser.add_argument("--duration", type=int, default=90,
                               help="giữ tải bao nhiêu giây (mặc định 90)")
    stress_parser.add_argument("--yes", action="store_true", help="bỏ qua bước hỏi xác nhận")
    stress_parser.set_defaults(func=cmd_stress)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
