"""In báo cáo ra terminal — bản thay thế htop cho ai thích dòng lệnh.

Không dùng thư viện màu mè: ký tự khối và emoji hiển thị đúng trên mọi terminal
hiện đại, kể cả qua ssh.
"""

from __future__ import annotations

LEVEL_ICONS = {"ok": "✅", "warning": "⚠️", "critical": "🔴"}


def bar(percent: float, width: int = 20) -> str:
    """Thanh tiến trình bằng ký tự khối, dễ đọc hơn con số trần."""
    filled = int(min(max(percent, 0), 100) / 100 * width)
    return "█" * filled + "░" * (width - filled)


def print_snapshot(snapshot: dict, assessment) -> None:  # noqa: ANN001
    """Bảng tóm tắt tình trạng máy."""
    memory, cpu = snapshot["memory"], snapshot["cpu"]
    icon = LEVEL_ICONS.get(assessment.level, "•")

    print(f"\n  {icon}  {assessment.label.upper()}  —  {snapshot['timestamp']}\n")
    print(f"  RAM  {bar(memory['percent'])}  {memory['percent']:>5.1f}%  "
          f"còn {memory['available_gb']:.1f}GB / {memory['total_gb']:.0f}GB")
    print(f"  CPU  {bar(cpu['percent'])}  {cpu['percent']:>5.1f}%  "
          f"{cpu['core_count']} nhân · hàng đợi x{cpu['load_ratio']}")

    swap = snapshot["swap"]
    if swap["total_gb"] > 0:
        print(f"  Swap {bar(swap['percent'])}  {swap['percent']:>5.1f}%  "
              f"{swap['used_gb']:.1f}GB mượn từ ổ cứng")

    for disk in snapshot.get("disks", []):
        print(f"  Ổ {disk['mount']:<9} {bar(disk['percent'])}  {disk['percent']:>5.1f}%  "
              f"còn {disk['free_gb']:.0f}GB")

    if snapshot.get("temperature"):
        print(f"  Nhiệt độ CPU: {snapshot['temperature']['current_c']:.0f}°C")
    for gpu in snapshot.get("gpus") or []:
        # Card ngủ thì mọi con số đều đáy — nói thẳng trạng thái thay vì "0%" trơ ra
        detail = [gpu.get("status_text") or f"dùng {gpu['utilization_pct']:.0f}%"]
        if gpu.get("temperature_c") is not None:
            detail.append(f"{gpu['temperature_c']:.0f}°C")
        if gpu.get("power_w") is not None:
            detail.append(f"{gpu['power_w']:.1f}W")
        if gpu.get("clock_mhz") is not None:
            detail.append(f"{gpu['clock_mhz']}MHz")
        print(f"  {gpu['name']}: {' · '.join(detail)}")

    print(f"\n  Ngốn nhất ({snapshot['process_total']} tiến trình đang chạy)")
    for app in snapshot.get("top_apps", []):
        print(f"    {app['icon']} {app['name']:<26} {app['memory_mb'] / 1024:>5.1f}GB "
              f"{app['memory_pct']:>5.1f}%  CPU {app['cpu_percent']:>5.1f}%  "
              f"({app['process_count']} tt)")

    if assessment.findings:
        print("\n  Vấn đề phát hiện được")
        for finding in assessment.findings:
            print(f"    {LEVEL_ICONS.get(finding.level, '•')} {finding.message}")
    for text in assessment.predictions:
        print(f"    🔮 {text}")
    for text in assessment.anomalies:
        print(f"    📈 {text}")
    print()


def print_analysis(analysis: dict) -> None:
    """Phần Claude viết."""
    print(f"  ▌ {analysis.get('headline', '')}\n")
    print(f"  {analysis.get('explanation', '')}\n")

    for culprit in analysis.get("culprits", []):
        print(f"    • {culprit['name']}: {culprit['reason']}")

    if analysis.get("advice"):
        print("\n  Nên làm:")
        for index, tip in enumerate(analysis["advice"], 1):
            print(f"    {index}. {tip}")

    print(f"\n  (nguồn: {analysis.get('source')})\n")


def print_alerts(alerts: list[dict]) -> None:
    if not alerts:
        print("Chưa có cảnh báo nào.")
        return

    for alert in alerts:
        icon = LEVEL_ICONS.get(alert["level"], "•")
        sent = "đã gửi Teams" if alert["channels"].get("teams") else "không gửi"
        print(f"{icon} {alert['created_at']}  {alert['headline']}  ({sent})")
        if alert["body"]:
            print(f"     {alert['body'][:160]}")
