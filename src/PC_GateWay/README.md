# PC Gateway

PC Gateway là lớp biên (edge) của Smart Warehouse. Ứng dụng nhận dữ liệu JSON từ ESP32 ESP-NOW Gateway qua USB/Serial, kiểm tra và chuẩn hóa telemetry, chạy phân tích/AI tại chỗ, lưu dữ liệu tạm thời khi mất Internet, sau đó đồng bộ telemetry, cảnh báo và trạng thái lên Core IoT. Gateway cũng nhận lệnh từ Core IoT hoặc từ rule/AI tại chỗ để gửi ngược về node qua ESP32.

## Phạm vi và nguyên tắc

- PC Gateway **không thay thế** ESP32 Gateway: ESP32 quản lý liên kết ESP-NOW; PC xử lý dữ liệu mức ứng dụng và kết nối cloud.
- Phân tích an toàn cần chạy cục bộ để hệ thống vẫn phát hiện rủi ro khi Internet không khả dụng.
- Quyết định điều khiển phải có thể truy vết: lưu nguồn quyết định, lý do, thời điểm và trạng thái ACK từ node.
- Chỉ một tiến trình được mở cổng Serial tại một thời điểm.

## Kiến trúc ứng dụng

```mermaid
flowchart LR
    ESP[ESP32 ESP-NOW Gateway]
    SERIAL[Serial adapter\nJSON Lines]
    VAL[Validation &\nnormalization]
    STORE[(SQLite queue\n& local history)]
    AI[Rule engine /\nEdge AI]
    CLOUD[Core IoT client\nMQTT or HTTPS]
    CMD[Command router]

    ESP <--> SERIAL
    SERIAL --> VAL
    VAL --> STORE
    VAL --> AI
    AI --> STORE
    STORE <--> CLOUD
    CLOUD --> CMD
    AI --> CMD
    CMD --> SERIAL
```

### Luồng xử lý telemetry

1. `SerialPC.receive()` đọc tối đa một dòng UTF-8, giới hạn bởi `MAX_LINE_SIZE`.
2. Parse JSON và xác thực schema/version/type.
3. Chuẩn hóa đơn vị, bổ sung `received_at` của gateway, loại gói trùng hoặc quá cũ.
4. Ghi nguyên bản đã hợp lệ vào SQLite/queue trước khi publish.
5. Đánh giá bằng rule engine và/hoặc Edge AI; lưu `ai_result` và cảnh báo nếu có.
6. Publish theo thứ tự lên Core IoT. Nếu lỗi mạng, giữ bản ghi pending và retry với exponential backoff.

### Luồng xử lý lệnh

1. Nhận command từ Core IoT hoặc từ quyết định cục bộ.
2. Kiểm tra quyền, schema, hạn dùng (`expires_at`) và node đích.
3. Lưu lệnh với trạng thái `pending`, gửi JSON Lines qua `SerialPC.send()`.
4. Chờ phản hồi `command_ack` từ ESP32/node; cập nhật `acknowledged`, `failed` hoặc `timeout`.

Trong bản demo, lệnh `fan.set` được định tuyến đến node trong kho, nơi cảm biến nhiệt độ không khí/nhiệt độ lương thực và điều khiển quạt được gộp chung.

## Giao thức Serial

- Cổng mặc định: `COM7` (cần đổi theo máy chạy gateway).
- Baud rate: `115200`.
- Một JSON object trên một dòng (`\n` là delimiter), UTF-8.
- Dữ liệu debug của ESP32 phải tách kênh hoặc tắt khi bridge đang hoạt động để không làm hỏng JSON stream.

Ví dụ telemetry nhận từ ESP32:

```json
{
  "type": "telemetry",
  "version": 1,
  "gateway_id": "gw-01",
  "node_id": "outdoor-01",
  "sequence": 12,
  "timestamp": "2026-12-01T08:30:00Z",
  "data": { "temperature_c": 32.0, "humidity_pct": 70.5 }
}
```

Ví dụ ACK lệnh nên được ESP32 chuyển về:

```json
{
  "type": "command_ack",
  "version": 1,
  "command_id": "cmd-20261201-0001",
  "target_node_id": "grain-01",
  "status": "acknowledged",
  "timestamp": "2026-12-01T08:31:01Z"
}
```

## Cấu trúc thư mục

```text
PC_GateWay/
├── app/
│   ├── main.py                 # Điểm khởi động ứng dụng (cần triển khai)
│   ├── communication/
│   │   └── Serial_client.py    # Serial JSON Lines: đã có
│   ├── config/
│   │   └── setting.py          # Cấu hình cổng, debug, DB, AI
│   ├── Core/
│   │   └── piline.py           # Orchestrator pipeline (cần triển khai)
│   ├── models/                 # telemetry, command, response, ai_result
│   ├── ai/                     # Rule engine / model Edge AI
│   ├── cloud/                  # MQTT hoặc HTTPS client Core IoT
│   ├── processing/             # Validate, normalize, deduplicate
│   └── storage/                # SQLite queue và local history
├── data/                       # Database runtime, không commit dữ liệu nhạy cảm
├── tests/                      # Unit/integration tests
└── requirements.txt
```

## Cài đặt môi trường phát triển

Yêu cầu Python 3.10+ và ESP32 Gateway đã nạp firmware bridge Serial/ESP-NOW.

```powershell
cd src/PC_GateWay
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Sao chép cấu hình mẫu (nên chuyển dần sang biến môi trường `.env`, không commit bí mật cloud):

```python
# app/config/setting.py
SERIAL_PORT = "COM7"       # ví dụ Windows, kiểm tra Device Manager
BAUD_RATE = 115200
SERIAL_TIMEOUT = 1
MAX_LINE_SIZE = 400
DATABASE_PATH = "data/granary.db"
AI_ENABLED = False
```

`app/main.py` và `app/Core/piline.py` hiện là khung trống, vì vậy chưa có lệnh chạy gateway hoàn chỉnh. Khi pipeline được triển khai, điểm vào khuyến nghị là:

```powershell
python app/main.py
```

## Lộ trình triển khai đề xuất

| Ưu tiên | Hạng mục | Tiêu chí hoàn thành |
| --- | --- | --- |
| P0 | Models Pydantic | Xác thực `telemetry`, `command`, `command_ack`; từ chối schema/version không hỗ trợ |
| P0 | Pipeline | Nhận Serial liên tục, không dừng khi gặp gói lỗi, đóng Serial an toàn |
| P0 | SQLite outbox | Không mất telemetry hợp lệ khi MQTT/API lỗi; gửi bù sau khi kết nối lại |
| P1 | Cloud client | MQTT QoS phù hợp, TLS, cấu hình qua `.env`, retry/backoff |
| P1 | Rule engine/AI | Tạo risk score/cảnh báo từ nhiệt độ không khí, nhiệt độ lương thực và dữ liệu ngoài kho |
| P1 | Command ACK | Theo dõi toàn bộ vòng đời lệnh đến node |
| P2 | Observability | Health check, metric số gói lỗi/mất/trùng, log có cấu trúc |

## Kiểm thử tối thiểu

- Đúng/sai JSON, UTF-8 lỗi, dòng vượt `MAX_LINE_SIZE`, gói thiếu trường bắt buộc.
- Mất kết nối Serial rồi cắm lại; không crash và tự kết nối lại có kiểm soát.
- MQTT/Core IoT không доступ: telemetry vẫn được xếp hàng và gửi bù theo đúng thứ tự.
- Lệnh quạt bị timeout, ACK thành công/thất bại và command ID trùng.
- Dữ liệu nhiệt độ bất thường phải tạo cảnh báo theo rule đã cấu hình, nhưng không phát lệnh lặp vô hạn.

## Trạng thái mã hiện tại

Đã có `SerialPC` trong `app/communication/Serial_client.py`: kết nối PySerial, đọc một JSON line, xử lý lỗi JSON/UTF-8 và gửi JSON kèm newline. Các module models, AI, cloud, storage, pipeline và entrypoint mới đang là skeleton; phần thiết kế trong tài liệu này là hợp đồng để triển khai chúng nhất quán.
