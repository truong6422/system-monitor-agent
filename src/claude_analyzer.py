"""Nhờ Claude diễn giải số liệu thành tiếng Việt đời thường.

Mục tiêu của prompt: người dùng cuối đọc xong biết NGAY máy đang sao và phải
làm gì, không phải tra Google xem "load average" hay "swap" nghĩa là gì.

Prompt được nén tối đa — chỉ gửi số liệu đã chắt lọc, không gửi snapshot thô,
vì daemon gọi hàm này mỗi 30 phút suốt cả ngày.
"""

from __future__ import annotations

import json

from . import analysis_fallback, claude_runner
from .config import Settings
from .threshold_engine import Assessment

_SYSTEM_RULES = """Bạn là trợ lý giải thích tình trạng máy tính cho người KHÔNG rành kỹ thuật.

Quy tắc bắt buộc:
- Viết tiếng Việt tự nhiên, như đang nói với đồng nghiệp, có đầy đủ dấu.
- TUYỆT ĐỐI không dùng thuật ngữ máy móc: không "swap", "load average", "RSS",
  "I/O", "throttle", "process". Thay bằng cách nói thường: "mượn ổ cứng làm RAM",
  "hàng đợi công việc", "bộ nhớ đang giữ", "đọc ghi ổ đĩa", "tự giảm tốc", "ứng dụng".
- Nói con số cụ thể kèm ý nghĩa: "còn 1.1GB trống, mở thêm 1 app nữa là hết".
- Lời khuyên phải là hành động bấm được ngay, không nói "nên tối ưu hệ thống".
- Ngắn gọn. explanation tối đa 3 câu.
- Không bịa số. Chỉ dùng số có trong dữ liệu được cung cấp.

Trả về DUY NHẤT một object JSON, không kèm lời dẫn, theo đúng khuôn:
{
  "headline": "1 câu ngắn dưới 60 ký tự tóm tắt tình trạng",
  "explanation": "2-3 câu giải thích chuyện gì đang xảy ra và vì sao đáng quan tâm",
  "culprits": [{"name": "tên app", "reason": "nó đang làm gì gây tốn tài nguyên"}],
  "advice": ["hành động cụ thể 1", "hành động cụ thể 2"]
}"""


def _compact_snapshot(snapshot: dict) -> dict:
    """Chắt lọc snapshot xuống còn thứ Claude thực sự cần để suy luận."""
    memory = snapshot["memory"]
    cpu = snapshot["cpu"]

    compact = {
        "thoi_diem": snapshot["timestamp"],
        "ram": {
            "da_dung_pct": memory["percent"],
            "con_trong_gb": memory["available_gb"],
            "tong_gb": memory["total_gb"],
        },
        "cpu": {
            "dang_dung_pct": cpu["percent"],
            "so_nhan": cpu["core_count"],
            "hang_doi_gap_may_lan_so_nhan": cpu["load_ratio"],
        },
        "bo_nho_muon_tu_o_cung": {
            "da_dung_pct": snapshot["swap"]["percent"],
            "da_dung_gb": snapshot["swap"]["used_gb"],
        },
        "o_dia": [
            {"o": disk["mount"], "da_dung_pct": disk["percent"], "con_trong_gb": disk["free_gb"]}
            for disk in snapshot.get("disks", [])
        ],
        "may_bat_lien_tuc_gio": snapshot.get("uptime_hours"),
        "app_ngon_nhat": [
            {
                "ten": app["name"],
                "lam_gi": app["role"],
                "ram_gb": round(app["memory_mb"] / 1024, 2),
                "ram_pct": app["memory_pct"],
                "cpu_pct": app["cpu_percent"],
                "so_tien_trinh": app["process_count"],
            }
            for app in snapshot.get("top_apps", [])[:6]
        ],
    }

    if snapshot.get("temperature"):
        compact["nhiet_do_cpu_c"] = snapshot["temperature"]["current_c"]

    gpus = snapshot.get("gpus")
    if gpus:
        # Nói rõ card đang ngủ, nếu không Claude dễ suy diễn "GPU 0%" thành có vấn đề.
        # Trên laptop Optimus, card ngủ vẫn 50°C vì dùng chung tản nhiệt với CPU —
        # không kèm ghi chú thì nhiệt độ đó bị hiểu nhầm là card đang chạy nóng.
        compact["card_do_hoa"] = [
            {
                "ten": gpu["name"],
                "tinh_trang": gpu.get("status_text", ""),
                "dang_ngu": gpu.get("idle", False),
                "dang_dung_pct": gpu["utilization_pct"],
                "bo_nho_pct": gpu["memory_pct"],
                "nhiet_do_c": gpu.get("temperature_c"),
                "dien_nang_w": gpu.get("power_w"),
            }
            for gpu in gpus
        ]

    return compact


def build_prompt(snapshot: dict, assessment: Assessment) -> str:
    """Dựng prompt hoàn chỉnh gửi cho Claude."""
    parts = [
        _SYSTEM_RULES,
        "",
        "Số liệu máy lúc này:",
        json.dumps(_compact_snapshot(snapshot), ensure_ascii=False, indent=1),
        "",
        f"Hệ thống chấm mức: {assessment.label.upper()}",
    ]

    if assessment.findings:
        parts.append("Các dấu hiệu phát hiện được:")
        parts += [f"- {finding.message}" for finding in assessment.findings]

    if assessment.predictions:
        parts.append("Dự báo theo xu hướng gần đây:")
        parts += [f"- {text}" for text in assessment.predictions]

    if assessment.anomalies:
        parts.append("Bất thường so với thói quen thường ngày của máy này:")
        parts += [f"- {text}" for text in assessment.anomalies]

    if assessment.level == "ok":
        parts.append(
            "Máy đang ổn — hãy xác nhận ngắn gọn là ổn và cho biết app nào đang dùng nhiều nhất. "
            "Đừng doạ người dùng, đừng bịa ra vấn đề, advice có thể để mảng rỗng."
        )
    else:
        parts.append(
            "Hãy giải thích cho người dùng hiểu vì sao máy đang như vậy, "
            "chỉ đích danh app gây ra, và khuyên họ làm gì ngay bây giờ."
        )

    return "\n".join(parts)


def analyse(snapshot: dict, assessment: Assessment, settings: Settings) -> dict:
    """Gọi Claude phân tích. Claude lỗi thì dùng bản dựng bằng Python.

    Không bao giờ ném lỗi ra ngoài: vòng lặp giám sát phải sống sót mọi tình huống.
    """
    try:
        result = claude_runner.run_prompt(
            build_prompt(snapshot, assessment), settings, log_prefix="analyze"
        )
        payload = claude_runner.extract_json(result.text)
        if not isinstance(payload, dict):
            raise claude_runner.ClaudeError("Claude trả về mảng, cần object.")
        return _normalise(payload, result.duration_seconds)
    except claude_runner.ClaudeError as exc:
        print(f"[WARN] Claude không phân tích được: {exc}")
        if not settings.claude_fallback:
            return {"headline": "", "explanation": "", "culprits": [], "advice": [],
                    "source": "error", "error": str(exc)[:300]}
        fallback = analysis_fallback.build(snapshot, assessment)
        fallback["error"] = str(exc)[:300]
        return fallback


def _normalise(payload: dict, duration: float) -> dict:
    """Ép output của Claude về đúng khuôn — model có thể trả thiếu field."""
    culprits = []
    for item in payload.get("culprits") or []:
        if isinstance(item, dict) and item.get("name"):
            culprits.append({"name": str(item["name"]), "reason": str(item.get("reason", ""))})
        elif isinstance(item, str):
            culprits.append({"name": item, "reason": ""})

    return {
        "headline": str(payload.get("headline", "")).strip()[:120],
        "explanation": str(payload.get("explanation", "")).strip(),
        "culprits": culprits[:5],
        "advice": [str(tip).strip() for tip in (payload.get("advice") or []) if str(tip).strip()][:4],
        "source": "claude",
        "duration_seconds": round(duration, 1),
    }
