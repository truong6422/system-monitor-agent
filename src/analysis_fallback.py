"""Dựng lời giải thích bằng Python thuần khi không gọi được Claude.

Vì sao cần: Claude có thể hết quota, mất mạng, hoặc timeout. Nếu lúc đó dashboard
trắng trơn thì đúng lúc máy sắp treo lại không có thông tin gì — tệ hơn cả htop.
Bản dự phòng này kém trau chuốt hơn nhưng vẫn là tiếng Việt đọc được.
"""

from __future__ import annotations

from .threshold_engine import LEVEL_CRITICAL, LEVEL_OK, LEVEL_WARNING, Assessment

_HEADLINES = {
    LEVEL_OK: "Máy đang chạy bình thường",
    LEVEL_WARNING: "Máy đang căng, nên để ý",
    LEVEL_CRITICAL: "Máy sắp quá tải, cần xử lý ngay",
}

# Lời khuyên theo loại vấn đề — viết theo hành động cụ thể, không nói chung chung
_ADVICE = {
    "memory": "Đóng bớt ứng dụng đang mở, đặc biệt là các tab trình duyệt không dùng.",
    "swap": "Máy đang mượn ổ cứng làm RAM nên chậm hẳn. Đóng bớt app để RAM thở.",
    "cpu": "Xem app nào đang chạy nặng ở bảng dưới, tạm dừng nếu chưa cần gấp.",
    "load": "Máy đang xử lý quá nhiều việc cùng lúc, chờ tác vụ hiện tại xong rồi hãy mở thêm.",
    "disk": "Dọn bớt file tạm, thùng rác, hoặc thư mục Downloads.",
    "temperature": "Kiểm tra quạt tản nhiệt và kê máy chỗ thoáng.",
    "gpu_memory": "Đóng bớt ứng dụng đồ hoạ hoặc tác vụ AI đang dùng card đồ hoạ.",
    "gpu_temp": "Card đồ hoạ đang nóng, giảm tải đồ hoạ hoặc kiểm tra tản nhiệt.",
    "process_memory": "Ứng dụng này đang giữ nhiều RAM bất thường, cân nhắc khởi động lại nó.",
    "process_cpu": "Ứng dụng này đang chiếm CPU, kiểm tra xem nó có bị treo không.",
}


def build(snapshot: dict, assessment: Assessment) -> dict:
    """Tạo kết quả phân tích cùng định dạng với bản của Claude."""
    memory = snapshot["memory"]
    cpu = snapshot["cpu"]

    if assessment.level == LEVEL_OK:
        explanation = (
            f"RAM dùng {memory['percent']:.0f}% (còn {memory['available_gb']:.1f}GB trống), "
            f"CPU {cpu['percent']:.0f}%. Không có gì đáng lo."
        )
    else:
        # Ghép các phát hiện lại — chúng đã được viết sẵn bằng tiếng người ở threshold_engine
        explanation = " ".join(finding.message for finding in assessment.findings[:3])
        if assessment.predictions:
            explanation += " " + assessment.predictions[0]

    culprits = [
        {
            "name": app["name"],
            "reason": f"{app['memory_mb'] / 1024:.1f}GB RAM · {app['cpu_percent']:.0f}% CPU",
        }
        for app in snapshot.get("top_apps", [])[:3]
    ]

    # Mỗi loại vấn đề chỉ khuyên 1 lần, giữ nguyên thứ tự nghiêm trọng
    seen: set[str] = set()
    advice: list[str] = []
    for finding in assessment.findings:
        tip = _ADVICE.get(finding.metric)
        if tip and tip not in seen:
            seen.add(tip)
            advice.append(tip)

    return {
        "headline": _HEADLINES[assessment.level],
        "explanation": explanation.strip(),
        "culprits": culprits,
        "advice": advice[:3],
        "source": "fallback",
    }
