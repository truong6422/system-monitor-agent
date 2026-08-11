# Cách hoạt động bên trong

Tài liệu cho người muốn sửa code. Phần dùng hằng ngày xem [README](../../README.vi.md).

*[English](../how-it-works.md)*

## Nguyên tắc xuyên suốt

**Claude không nằm trên đường đi bắt buộc.** Mọi việc thiết yếu — đọc số liệu,
chấm ngưỡng, quyết định có cảnh báo hay không, gửi Teams — đều là Python thuần.
Claude chỉ thêm phần diễn giải. Mất mạng hay hết quota thì cảnh báo vẫn chạy, chỉ
kém trau chuốt (có `analysis_fallback.py` dựng câu thay thế).

Hệ quả thiết kế: `claude_analyzer.analyse()` **không bao giờ ném lỗi ra ngoài**.

## Vòng lặp chính

`monitor_daemon.py` mỗi vòng:

1. `system_metrics.collect()` — chụp toàn cảnh
2. `threshold_engine.evaluate()` — chấm mức ok / warning / critical
3. `baseline_store.record()` — ghi lịch sử **trước** khi phân tích, vì dự báo của
   vòng sau cần mẫu này
4. `state_store.save_state()` — ghi ngay, **trước** khi hỏi Claude
5. Nếu cần: gọi Claude rồi ghi lại lần nữa
6. `AlertGate.observe()` — quyết định có làm phiền ai không

Thứ tự bước 4 và 5 quan trọng: Claude mất 15–20 giây. Ghi sau thì suốt quãng đó
dashboard tưởng daemon chết, và mỗi lần khởi động lại có một khoảng trắng như vậy.

## Nhịp đo thích ứng

```
máy đang quá tải          → 2 giây  (cần số liệu dày để dựng lại diễn biến)
có người mở dashboard     → 2 giây  (nhìn cho mượt)
còn lại                   → 15 giây (đỡ hao pin, đỡ phình DB)
```

Cách biết "có người đang xem": web `touch` file `data/viewer-ping` mỗi khi
dashboard hỏi số liệu, daemon đọc `mtime`. Không cần cổng, không cần khoá, không
ghi SQLite ở đường đi nóng. `viewer_presence.touch()` tự giới hạn 3 giây/lần để
khỏi ghi đĩa liên tục.

## Gộp tiến trình theo ứng dụng

`process_grouper.py` gom 60 tiến trình Chrome thành một dòng. Vài điểm dễ sai:

- **Phải mồi bộ đếm CPU** (`prime_cpu_counters()`) lúc khởi động. psutil tính
  `cpu_percent` theo chênh lệch giữa hai lần gọi; không mồi thì lần đo đầu tiên
  mọi app đều báo 0%.
- **Chia cho số nhân.** psutil trả 800% khi một app chiếm trọn 8 nhân; người dùng
  cần thấy "67% toàn máy".
- **Cộng RSS là hơi thừa** vì các tiến trình Chrome dùng chung bộ nhớ. Tính USS
  chính xác hơn nhưng rất chậm; `top`/`htop` cũng cộng RSS nên sai số chấp nhận được.
- **Xếp hạng có trọng số CPU**: `memory_mb + cpu_percent * 50`. Không nhân lên thì
  app ăn 100% CPU mà ít RAM sẽ không bao giờ lọt bảng — đúng lúc nó là thủ phạm.

`friendly_names.py` dịch tên sang tiếng người. Duyệt khoá dài trước để "chromium"
không bị "chrome" nuốt. Với `node`/`python`/`java` thì moi thêm tên script từ dòng
lệnh, vì ba cái tên đó quá chung chung.

## Baseline — học thói quen của máy

`baseline_store.py` dùng **trung vị**, không phải trung bình: một lần build nặng
kéo trung bình lên cao suốt cả tuần, còn trung vị miễn nhiễm với ngoại lệ.

So sánh ưu tiên **cùng khung giờ** — máy lúc 9h sáng (vừa bật) khác hẳn lúc 15h
(mở đủ thứ). Không đủ mẫu cùng giờ thì lùi về toàn bộ lịch sử.

Cần ít nhất 30 mẫu mới dám kết luận (`baseline.min_samples`). Nhờ đó mới nói được
"Chrome đang ăn gấp 3 lần thường ngày" thay vì chỉ "Chrome đang ăn 5GB".

## Dự báo

`trend_predictor.py` — hồi quy tuyến tính bình phương tối thiểu trên các mẫu 10
phút gần nhất. Đơn giản, đủ tốt cho một đường tăng đều, và **giải thích được**.

Ngưỡng RAM đặt ở 95% chứ không phải 100%: qua mốc đó hệ thống đã swap dữ dội và
mọi thao tác đã giật, cảnh báo lúc 100% là quá muộn.

Dốc nhỏ hơn 0.15%/phút coi như đi ngang, tránh dự báo từ nhiễu. Cần ít nhất 6 mẫu.

## Chống spam cảnh báo

Phần khó nhất của hệ giám sát không phải phát hiện sự cố mà là **không gửi spam**.
Máy dev vượt ngưỡng CPU vài chục lần mỗi ngày; báo hết thì sau hai ngày cả team
tắt thông báo, và cảnh báo thật cũng chìm theo.

`notifier.AlertGate` có bốn lớp, theo thứ tự:

1. **Ngưỡng mức** (`MIN_ALERT_LEVEL`) — mặc định chỉ báo `critical`.
2. **Xác nhận** — mức phải giữ nguyên N lần đo liên tiếp. *Ngoại lệ:* mức
   `critical` được bỏ qua bước này, vì lúc máy sắp treo thì chờ thêm 15 giây là
   quá muộn. Mức `warning` thì không được ngoại lệ — đó chính là loại hay spike.
3. **Cooldown** — cùng một mức thì im lặng 15 phút.
4. **Leo thang** — `warning → critical` phá cooldown, báo ngay.

Tin "đã trở lại bình thường" gửi đúng một lần, và chỉ khi trước đó đã thực sự báo
sự cố. Nó ghi ở mức `ok` nên `recent_alerts()` phải cố ý giữ lại mức này, nếu
không lịch sử chỉ còn một nửa câu chuyện.

## Máy hai card đồ hoạ

Laptop Optimus có GPU rời (NVIDIA) và GPU tích hợp (AMD). Với `on-demand`, card
rời ngủ cho tới khi app gọi đích danh — nên **card tích hợp mới là thứ đang vẽ
màn hình**, kể cả khi phát video 4K.

Hai cái bẫy đã gặp:

- **Nhiệt độ không nói lên gì.** Card rời ngủ vẫn 50°C vì dùng chung khối tản
  nhiệt với CPU. Phân biệt bằng **điện năng** (1W ngủ / 20–50W chạy) và **xung
  nhân** (300MHz / ~1600MHz).
- **`--query-compute-apps` chỉ thấy tiến trình CUDA (type C)**, bỏ sót tiến trình
  đồ hoạ (type G) — nghĩa là bỏ sót game và Blender đang render. Phải dùng
  `nvidia-smi pmon`. Lệnh này lấy mẫu ~1 giây nên chỉ gọi khi card đã thức.

Card tích hợp không bị chấm ngưỡng bộ nhớ: nó mượn RAM hệ thống, phần đó đầy là
chuyện thường và RAM đã có mục riêng.

## Gửi Teams

`teams_notifier.py` chỉ lo việc gửi. Nội dung và **tên các trường JSON** nằm hết
trong `config/teams-message.yaml`.

Cái bẫy lớn nhất: flow Power Automate **ghép chuỗi** giá trị vào giữa một khối
JSON Adaptive Card dán sẵn, và **không escape gì cả**. Nên phải tự escape, đúng
thứ tự này:

1. `\` → `\\` (trước tiên, không thì bước 3 bị nhân đôi lây)
2. `"` → `\"` (Claude hay viết `bấm "Ctrl+Shift+Esc"`, đủ để vỡ JSON)
3. xuống dòng → `\n` dạng hai ký tự

Tắt bằng `TEAMS_ESCAPE_NEWLINES=0` nếu flow nhận text thô không qua card.

Xem [teams-flow-setup.md](teams-flow-setup.md) để biết cách đổi flow sang dạng nhận nội dung tự do.

## Cơ sở dữ liệu

Một file SQLite, bốn bảng. **WAL bắt buộc** vì daemon và web là hai tiến trình
chạy song song. `db.py` giữ toàn bộ định nghĩa bảng và cách mở kết nối — gộp về
một chỗ để hai store không lệch cấu hình rồi sinh lỗi khoá rất khó lần.

| Bảng | Nội dung | Dọn khi |
|---|---|---|
| `samples` | Số liệu toàn máy | quá 7 ngày |
| `app_samples` | RAM/CPU từng app | quá 7 ngày |
| `current_state` | Đúng 1 dòng, ảnh chụp mới nhất | ghi đè |
| `alerts` | Lịch sử cảnh báo | quá 30 ngày |

## Thử nghiệm

`stress_tester.py` tạo tải thật để kiểm tra toàn chuỗi. Các lớp an toàn: chừa ít
nhất 700MB RAM, có thời hạn cứng, Ctrl+C thả ngay, tự dừng cấp phát nếu RAM trống
tụt dưới mức nguy hiểm. Ghi vào từng trang nhớ khi cấp phát, nếu không Linux chỉ
hứa cấp mà chưa cấp thật.

Nhớ `alerts --clear` trước khi thử lại — cooldown tính theo cảnh báo gần nhất.

## Những chỗ dễ sai khi sửa code

- Sửa `AlertGate` thì chạy `tests/test_alert_gate.py` — logic ở đó dày đặc trường
  hợp biên, và một test viết lỏng từng che mất lỗi "spike đơn lẻ cũng bắn cảnh báo".
- Thêm biến vào mẫu tin nhắn thì thêm cả vào `build_variables()`, nếu không nó
  hiện dấu gạch. Biến sai tên **không** làm hỏng tin — đó là chủ ý.
- Mọi chuỗi gửi tới người dùng cuối phải là tiếng người: không "swap", không
  "load average", không "RSS". Quy tắc này nằm trong prompt của Claude và trong
  `threshold_checks.py`.
