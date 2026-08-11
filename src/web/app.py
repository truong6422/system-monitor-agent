"""Dashboard sức khoẻ máy — FastAPI + Jinja, chỉ bind 127.0.0.1.

Không có đăng nhập: dashboard chỉ lắng nghe trên loopback của chính máy này.
Muốn xem từ xa thì dựng tunnel như daily-agent, và khi đó phải tự thêm lớp bảo vệ.

Trang HTML chỉ render khung; số liệu do JavaScript nạp từ /api/state mỗi 5 giây
để khỏi phải tải lại cả trang.
"""

from __future__ import annotations

import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .. import baseline_store, claude_analyzer, state_store, threshold_engine, viewer_presence
from ..collectors import process_grouper, system_metrics
from ..config import settings, thresholds

WEB_DIR = Path(__file__).parent
TEMPLATES = Jinja2Templates(directory=str(WEB_DIR / "templates"))

# Chặn bấm "Phân tích ngay" liên tục — mỗi lần gọi Claude tốn vài giây và quota
_MANUAL_ANALYSIS_COOLDOWN_SECONDS = 30
_last_manual_analysis = 0.0

# Số điểm tối đa gửi cho 1 biểu đồ. 24 giờ dữ liệu đo mỗi 5 giây là ~17000 điểm —
# vẽ hết thì trình duyệt đứng hình mà mắt cũng không phân biệt được.
_MAX_CHART_POINTS = 240


@asynccontextmanager
async def lifespan(_app: FastAPI):
    baseline_store.init_db()
    state_store.init_db()
    yield


app = FastAPI(title="Sức khoẻ máy", docs_url=None, redoc_url=None, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(WEB_DIR / "static")), name="static")


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return TEMPLATES.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "machine_label": settings.machine_label,
            "refresh_seconds": max(settings.sample_interval_active, 1),
        },
    )


@app.get("/api/state")
def api_state() -> JSONResponse:
    """Trạng thái mới nhất do daemon ghi.

    Daemon chưa chạy thì tự đo tại chỗ để dashboard vẫn có số liệu — người dùng
    mở web lên mà thấy trang trắng sẽ tưởng app hỏng.
    """
    # Báo cho daemon biết có người đang xem để nó chuyển sang nhịp đo nhanh
    viewer_presence.touch()

    state = state_store.get_state()
    if not state.get("snapshot"):
        state = _measure_now()

    state["daemon_running"] = _is_fresh(state.get("updated_at"))
    return JSONResponse(state)


@app.post("/api/analyze")
def api_analyze() -> JSONResponse:
    """Bấm nút 'Phân tích ngay' — gọi Claude ngoài lịch định kỳ."""
    global _last_manual_analysis

    elapsed = time.monotonic() - _last_manual_analysis
    if elapsed < _MANUAL_ANALYSIS_COOLDOWN_SECONDS:
        return JSONResponse(
            {"error": f"Vừa phân tích xong, thử lại sau "
                      f"{_MANUAL_ANALYSIS_COOLDOWN_SECONDS - elapsed:.0f} giây."},
            status_code=429,
        )

    state = state_store.get_state()
    snapshot = state.get("snapshot") or _measure_now()["snapshot"]
    assessment = threshold_engine.evaluate(snapshot, thresholds)
    analysis = claude_analyzer.analyse(snapshot, assessment, settings)

    state_store.save_state(snapshot, assessment.to_dict(), analysis)
    _last_manual_analysis = time.monotonic()
    return JSONResponse({"analysis": analysis, "assessment": assessment.to_dict()})


@app.get("/api/history")
def api_history(minutes: int = 60) -> JSONResponse:
    """Chuỗi số liệu cho các biểu đồ đường.

    Trả đủ 5 chỉ số để dashboard vẽ được cả biểu đồ tổng lẫn biểu đồ đào sâu
    từng thông số, chỉ với một lần gọi mạng.
    """
    samples = baseline_store.recent_samples(min(minutes, 1440))

    # Quá nhiều điểm chỉ làm biểu đồ rối và nặng máy; lấy mẫu thưa cho khoảng dài.
    step = max(1, len(samples) // _MAX_CHART_POINTS)
    thinned = samples[::step] if step > 1 else samples

    return JSONResponse({
        "minutes": minutes,
        "sampled_every": step,
        "points": [
            {
                "at": row["recorded_at"],
                "cpu": row["cpu_percent"],
                "memory": row["memory_pct"],
                "swap": row["swap_pct"],
                "disk": row["disk_pct"],
                "load": row["load_ratio"],
            }
            for row in thinned
        ],
    })


@app.get("/api/app-history")
def api_app_history(minutes: int = 60, top: int = 5) -> JSONResponse:
    """Diễn biến RAM của từng ứng dụng — để thấy app nào đang phình dần."""
    series = baseline_store.app_history(min(minutes, 1440), min(top, 10))
    return JSONResponse({"series": series})


def _measure_now() -> dict:
    """Đo tại chỗ khi chưa có dữ liệu từ daemon.

    Không mồi được bộ đếm CPU trong 1 request nên % CPU của từng app sẽ là 0 —
    chấp nhận được, vì đây chỉ là đường lùi tạm thời.
    """
    process_grouper.prime_cpu_counters()
    snapshot = system_metrics.collect(
        top_n=int(thresholds.num("process.top_n", 8)),
        min_memory_mb=thresholds.num("process.min_memory_mb", 50),
    )
    assessment = threshold_engine.evaluate(snapshot, thresholds)
    return {
        "snapshot": snapshot,
        "assessment": assessment.to_dict(),
        "analysis": {},
        "analysed_at": None,
        "updated_at": snapshot["timestamp"],
    }


def _is_fresh(updated_at: str | None, max_age_seconds: int = 60) -> bool:
    """Dữ liệu có mới không — dùng để hiện cảnh báo 'daemon chưa chạy'."""
    if not updated_at:
        return False
    from datetime import datetime

    try:
        age = (datetime.now() - datetime.fromisoformat(updated_at)).total_seconds()
    except ValueError:
        return False
    return age <= max_age_seconds


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=settings.dashboard_host, port=settings.dashboard_port,
                log_level="warning")
