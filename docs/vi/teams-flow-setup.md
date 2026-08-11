# Sửa flow Teams để nhận nội dung tự do

*[English](../teams-flow-setup.md)*

## Vấn đề

Flow Power Automate hiện tại dán sẵn một Adaptive Card có **FactSet với 4 nhãn cứng**:

```
Công việc:  «statWork»
Git:        «statGit»
Redmine:    «statRedmine»
Claude:     «statClaude»
```

Nhãn nằm ngay trong card nên **dù gửi gì, Teams cũng chỉ hiện đúng 4 nhãn đó**.
Trường `text` bị bỏ qua hoàn toàn. Đây là lý do tin nhắn giám sát máy hiện ra
"Công việc / Git / Redmine / Claude" với giá trị trống.

Sửa ở code không giải quyết được — phải đổi card trong flow.

## Cách sửa

Thay FactSet bằng **một TextBlock nhận nội dung tự do**. Từ đó về sau, muốn đổi
nội dung tin nhắn chỉ cần sửa file YAML trong dự án, không phải đụng vào flow nữa.

### Các bước

1. Mở [make.powerautomate.com](https://make.powerautomate.com) → **My flows**
2. Mở flow đang dùng → **Edit**
3. Bấm vào bước **"Post card in a chat or channel"** (bước có ô "Thẻ thích nghi")
4. **Xoá sạch** nội dung trong ô đó, dán khối bên dưới vào
5. **Save**

Không cần chọn trường động bằng tay — các `@{triggerBody()?['...']}` bên dưới
đã là expression, Power Automate tự hiểu.

### Card mới — dán nguyên khối này

```json
{
  "type": "AdaptiveCard",
  "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
  "version": "1.4",
  "body": [
    {
      "type": "TextBlock",
      "text": "@{triggerBody()?['title']}",
      "weight": "Bolder",
      "size": "Medium",
      "wrap": true
    },
    {
      "type": "TextBlock",
      "text": "@{triggerBody()?['text']}",
      "wrap": true,
      "spacing": "Medium"
    }
  ],
  "actions": [
    {
      "type": "Action.OpenUrl",
      "title": "@{coalesce(triggerBody()?['actionLabel'], 'Mở dashboard')}",
      "url": "@{coalesce(triggerBody()?['actionUrl'], 'http://127.0.0.1:8770')}"
    }
  ]
}
```

`coalesce` là để nút không vỡ nếu một tin nào đó quên gửi hai trường cuối.

### Nếu card trên không chạy

Designer Power Automate mới hiển thị trường động dạng **chip màu tím** và đôi khi
không chịu nhận expression gõ tay. Khi đó dùng bản tối giản này: dán vào, rồi
xoá hai chữ `CHEN_TITLE` / `CHEN_TEXT` và chọn trường `title` / `text` từ bảng
gợi ý bên phải (đúng cách bạn vẫn gắn `title` từ trước).

```json
{
  "type": "AdaptiveCard",
  "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
  "version": "1.4",
  "body": [
    {
      "type": "TextBlock",
      "text": "CHEN_TITLE",
      "weight": "Bolder",
      "size": "Medium",
      "wrap": true
    },
    {
      "type": "TextBlock",
      "text": "CHEN_TEXT",
      "wrap": true,
      "spacing": "Medium"
    }
  ]
}
```

Bản này bỏ luôn nút bấm — nút là thứ dễ làm card lỗi nhất khi URL rỗng, mà
đường dẫn dashboard chỉ chạy trên chính máy đó nên bấm từ điện thoại cũng không
mở được. Thêm lại sau khi đã chắc phần nội dung hiển thị đúng.

### Xem flow lỗi ở đâu

Gửi được (HTTP 202) mà Teams không hiện gì thì lỗi nằm trong flow, không phải ở code:

**My flows** → bấm tên flow → **28-day run history** ở cuối trang → mở lượt chạy
gần nhất → bước nào có ❌ đỏ chính là chỗ hỏng.

Lỗi hay gặp: `InvalidTemplate` (card JSON sai cú pháp) hoặc
`BadRequest: The adaptive card is invalid` (card parse được nhưng Teams từ chối,
thường do có trường rỗng hoặc expression chưa được thay bằng giá trị thật).

Chỉ còn **một** TextBlock cho nội dung, thay cho FactSet 4 nhãn cứng — đó chính
là chỗ khiến mọi tin nhắn trước đây đều hiện "Công việc / Git / Redmine / Claude".

### Cập nhật JSON schema của trigger

Bước **"When a Teams webhook request is received"** có ô **Request Body JSON Schema**.
Thay bằng:

```json
{
  "type": "object",
  "properties": {
    "title":       { "type": "string" },
    "text":        { "type": "string" },
    "actionLabel": { "type": "string" },
    "actionUrl":   { "type": "string" }
  }
}
```

Schema này chỉ khai báo 4 trường, nhưng gửi thừa trường khác vẫn không sao —
Power Automate bỏ qua trường lạ chứ không báo lỗi.

## Vì sao chỉ còn 4 trường

Bốn trường này đủ cho mọi loại tin nhắn, vì phần thay đổi nằm hết trong `text`:

| Trường | Vai trò |
|---|---|
| `title` | Dòng tiêu đề in đậm |
| `text` | Toàn bộ nội dung, hiểu Markdown |
| `actionLabel` | Chữ trên nút |
| `actionUrl` | Nút bấm mở link nào |

Muốn đổi bố cục tin nhắn về sau → sửa `config/teams-message.yaml`, không cần
mở lại Power Automate.

## Markdown dùng được trong `text`

Adaptive Card hiểu một phần Markdown:

```
**đậm**        _nghiêng_        [chữ](https://link)
- gạch đầu dòng
```

Dòng trống ngăn hai đoạn. Xuống dòng đơn thì dùng hai dấu cách ở cuối dòng.

## Lưu ý về ký tự xuống dòng

Power Automate chèn giá trị của ta vào **giữa khối JSON** của card. Ký tự xuống
dòng thật sẽ làm vỡ khối JSON đó và Teams không hiện gì cả.

Code đã tự xử lý: gửi `\n` dạng hai ký tự thay vì xuống dòng thật
(`TEAMS_ESCAPE_NEWLINES=1`, bật mặc định). Nếu flow của bạn nhận text thô
mà không qua Adaptive Card thì đặt `TEAMS_ESCAPE_NEWLINES=0` trong `.env`.

## Kiểm tra sau khi sửa

```bash
.venv/bin/python -m src.cli teams-preview --kind alert   # xem JSON sẽ gửi
.venv/bin/python -m src.cli teams-test --kind alert      # gửi thật
```

Nếu Teams vẫn hiện nhãn cũ → flow chưa được **Save**, hoặc bạn đang sửa nhầm flow
(kiểm tra lại URL webhook trong `.env` trỏ tới flow nào).

## Dùng chung cho daily-agent

`daily-agent` đã được chỉnh gửi cùng bộ 4 trường này, nên **một flow phục vụ được
cả hai ứng dụng**. Không cần tạo flow riêng, không cần giữ hai định dạng.
