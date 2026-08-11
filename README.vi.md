# system-monitor-agent

Giám sát máy và để Claude giải thích bằng tiếng người.

*[English](README.md)*

htop cho bạn một bảng số. Cái này cho bạn một câu:

> ⚠️ **Chrome đang ăn 9.2GB RAM, gấp 3 lần thường ngày**
> Máy chỉ còn 1.1GB trống — mở thêm một app nữa là bắt đầu ì.
> → Đóng bớt thẻ Chrome, ưu tiên thẻ video và mạng xã hội.

Cảnh báo được gửi lên Microsoft Teams **trước khi** máy quá tải, không phải sau.

---

## Khác gì htop

| | htop | system-monitor-agent |
|---|---|---|
| Ngôn ngữ | `load avg`, `RSS`, `swap` | tiếng Việt đời thường |
| Tiến trình | 60 dòng `chrome --type=renderer` | 1 dòng "Google Chrome · 22 tiến trình" |
| Ngưỡng | cố định, giống mọi máy | tự học thói quen của **máy này** |
| Thời điểm | cho biết máy **đang** sao | cảnh báo máy **sắp** sao |
| Kết luận | tự bạn suy ra | Claude viết sẵn + khuyên làm gì |
| Báo cho team | không | Teams |

## Cài đặt

```bash
cd ~/project/Myproject/system-monitor-agent
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

cp .env.example .env && chmod 600 .env
$EDITOR .env          # điền TEAMS_WEBHOOK_URL, đặt DRY_RUN=1 lúc đầu
```

Yêu cầu: Python 3.10+, `claude` CLI đã đăng nhập. `nvidia-smi` và `lm-sensors`
là tuỳ chọn — thiếu thì phần GPU/nhiệt độ tự ẩn đi.

## Dùng

```bash
.venv/bin/python -m src.cli once         # đo 1 lần, in bảng ra terminal
.venv/bin/python -m src.cli analyze      # đo 1 lần + Claude giải thích
.venv/bin/python -m src.cli watch        # giám sát liên tục
.venv/bin/python -m src.cli serve        # dashboard http://127.0.0.1:8770
.venv/bin/python -m src.cli teams-test   # thử webhook Teams
.venv/bin/python -m src.cli alerts       # lịch sử cảnh báo
.venv/bin/python -m src.cli alerts --clear    # xoá lịch sử để thử lại từ đầu
.venv/bin/python -m src.cli teams-preview     # xem trước JSON sẽ gửi, không gửi
.venv/bin/python -m src.cli stress       # làm máy căng thật để thử cảnh báo
```

## Thử xem cảnh báo có chạy không

Cách duy nhất để biết chắc là làm máy căng thật rồi xem thông báo có tới không.
Cần `watch` đang chạy song song thì mới có cái gì đó phát hiện ra tải.

```bash
.venv/bin/python -m src.cli stress --level warning --duration 60
.venv/bin/python -m src.cli alerts        # xem cảnh báo vừa sinh ra
```

`--level critical` đẩy RAM lên ~94% để thử mức quá tải. Chỉ dùng khi đã đóng bớt
việc đang làm — máy sẽ chậm hẳn trong lúc chạy.

Các lớp an toàn: luôn chừa lại ít nhất 700MB RAM cho hệ thống, có thời hạn cứng,
Ctrl+C thả ngay, và tự dừng cấp phát nếu RAM trống tụt xuống mức nguy hiểm.

## Nhịp đo thích ứng

| Tình huống | Nhịp đo |
|---|---|
| Bạn đang mở dashboard | 2 giây — số liệu chạy gần như thời gian thực |
| Không ai xem | 15 giây — đỡ hao pin, đỡ phình cơ sở dữ liệu |
| Máy đang quá tải | 2 giây, kể cả khi không ai nhìn |

Cách hoạt động: web chạm vào file `data/viewer-ping` mỗi khi dashboard hỏi số liệu,
daemon đọc thời điểm sửa đổi của file đó. Không cần cổng, không cần khoá.
Chỉnh bằng `SAMPLE_INTERVAL_ACTIVE_SECONDS` / `SAMPLE_INTERVAL_IDLE_SECONDS`.

## Máy hai card đồ hoạ

Laptop Optimus (`prime-select on-demand`) có hai GPU, dashboard theo dõi cả hai:

| | Card tích hợp (AMD) | Card rời (NVIDIA) |
|---|---|---|
| Ai dùng nó | Mọi app: Chrome, video 4K, giao diện | Chỉ app gọi đích danh |
| Thường thấy | 5-30% | 0%, ngủ |
| Điện năng | vài watt | 1W lúc ngủ, 20-50W lúc chạy |

Card rời ngủ gần như cả ngày là **bình thường và tốt** — nó tiết kiệm pin.
Đừng nhìn nhiệt độ để đoán nó có chạy hay không: card ngủ vẫn 50°C vì dùng chung
khối tản nhiệt với CPU. Bằng chứng thật là **điện năng** và **xung nhân**, đó cũng
là hai thứ code dùng để phân biệt.

Đánh thức card rời khi cần:

```bash
prime-run blender        # hoặc bất kỳ app đồ hoạ nào
```

Tác vụ CUDA (PyTorch, Ollama, `ffmpeg -hwaccel cuda`, Blender chọn CUDA/OptiX)
tự dùng card rời, không cần lệnh này.

Cách đọc số liệu: NVIDIA qua `nvidia-smi` — dùng `pmon` để thấy cả tiến trình đồ
hoạ (type G), vì `--query-compute-apps` chỉ thấy type C nên bỏ sót game và Blender.
AMD tích hợp đọc qua sysfs của driver amdgpu, không cần cài thêm gì.

## Chống spam cảnh báo

Bốn lớp, vì hệ giám sát chết không phải do báo thiếu mà do báo thừa đến mức
mọi người tắt thông báo:

1. **Ngưỡng mức** — mặc định `MIN_ALERT_LEVEL=critical`, chỉ báo khi QUÁ TẢI.
   Mức "đang căng" xảy ra vài chục lần mỗi ngày trên máy dev nên không gửi và
   không ghi lịch sử. Đổi thành `warning` nếu muốn nhận cả mức đó.
2. **Xác nhận** — mức phải giữ nguyên 3 lần đo liên tiếp mới tính.
   Mức "quá tải" thì báo ngay, không chờ.
3. **Cooldown** — cùng một mức thì im lặng 15 phút sau mỗi lần báo.
4. **Leo thang** — chuyển từ "đang căng" sang "quá tải" thì phá cooldown, báo ngay.

Thử lại từ đầu bằng `alerts --clear`: cooldown tính theo cảnh báo gần nhất, còn
bản ghi cũ thì lần thử tiếp theo sẽ im lặng, rất dễ tưởng là hỏng.

## Kiến trúc

```
mỗi 5 giây     đọc /proc (psutil) → chấm ngưỡng → ghi SQLite
                                        ↓
mỗi 30 phút    Claude viết lại thành tiếng người
hoặc khi đổi mức        ↓
                    Teams + dashboard
```

Claude **chỉ** làm phần suy luận. Mọi I/O — đọc số liệu, ghi SQLite, gửi Teams —
do Python làm. Nhờ vậy mất mạng hay hết quota Claude thì cảnh báo vẫn chạy, chỉ
mất phần diễn giải trau chuốt (có bản dựng sẵn bằng Python thay thế).

| File | Vai trò |
|---|---|
| `src/collectors/system_metrics.py` | Chụp toàn cảnh máy |
| `src/collectors/process_grouper.py` | Gộp tiến trình theo app |
| `src/collectors/friendly_names.py` | `postgres` → "PostgreSQL · cơ sở dữ liệu" |
| `src/collectors/gpu_metrics.py` | Card rời NVIDIA qua `nvidia-smi` |
| `src/collectors/amd_gpu_metrics.py` | Card tích hợp AMD qua sysfs |
| `src/viewer_presence.py` | Biết có ai đang mở dashboard để đổi nhịp đo |
| `src/message_template.py` | Dựng tin nhắn từ `config/teams-message.yaml` |
| `src/stress_tester.py` | Tạo tải giả để thử cảnh báo |
| `src/db.py` | Kết nối SQLite + định nghĩa bảng, dùng chung cho các store |
| `src/baseline_store.py` | Học mức bình thường của máy này |
| `src/state_store.py` | Trạng thái hiện tại + lịch sử cảnh báo |
| `src/trend_predictor.py` | Dự báo "còn 8 phút nữa hết RAM" |
| `src/threshold_checks.py` | Kiểm tra từng chỉ số, viết ra tiếng người |
| `src/threshold_engine.py` | Tổng hợp thành mức ok/căng/quá tải |
| `src/claude_analyzer.py` | Prompt + parse kết quả Claude |
| `src/analysis_fallback.py` | Bản mô tả dựng bằng Python khi Claude lỗi |
| `src/notifier.py` | Quyết định khi nào nên làm phiền team |
| `src/terminal_report.py` | In bảng ra terminal |
| `src/monitor_daemon.py` | Vòng lặp chính |
| `src/web/app.py` | API + trang dashboard |
| `src/web/static/charts-*.js` | Biểu đồ ECharts |

## Đổi nội dung tin nhắn Teams

Toàn bộ tin nhắn nằm trong `config/teams-message.yaml`, kể cả TÊN các trường JSON
gửi đi. Sửa file đó là đổi được bố cục — không cần đụng code, không cần khởi động lại.

Nhưng nội dung **hiển thị** trên Teams do flow Power Automate quyết định: nếu flow
dán sẵn một Adaptive Card có nhãn cứng thì dù gửi gì cũng chỉ hiện nhãn đó.
Xem `docs/vi/teams-flow-setup.md` để đổi flow sang dạng nhận nội dung tự do.

## Về dashboard

Nền tối cố định. Biểu đồ vẽ bằng **ECharts**, file thư viện nằm sẵn trong
`src/web/static/lib/` — trang không gọi ra Internet, mở được cả khi máy mất mạng,
và mất mạng đúng là lúc cần nhìn dashboard nhất.

Năm biểu đồ, mỗi cái trả lời một câu hỏi:

| Biểu đồ | Trả lời |
|---|---|
| Diễn biến theo thời gian | Máy đang tốt lên hay xấu đi? (15 phút → 24 giờ) |
| Bộ nhớ RAM đang đi đâu | App nào chiếm chỗ, còn trống bao nhiêu |
| Từng nhân CPU | Máy nghẽn 1 nhân hay đang gồng hết sức |
| Ứng dụng nào đang phình dần | App nào giữ bộ nhớ mà không nhả ra |
| Dung lượng ổ đĩa | Ổ nào sắp hết chỗ |

## Test

```bash
.venv/bin/python -m pytest tests/ -q
```

## Riêng tư

- Dashboard chỉ bind `127.0.0.1`, không có đăng nhập. Muốn xem từ xa phải tự
  dựng tunnel và tự thêm lớp bảo vệ.
- Prompt gửi cho Claude chứa **tên ứng dụng** đang chạy và số liệu tài nguyên.
  Không gửi nội dung file, dòng lệnh đầy đủ, hay biến môi trường.
- `.env` nằm trong `.gitignore`. Đừng commit webhook.
