# Smart Warehouse — Nhà kho lương thực thông minh

Hệ thống giám sát điều kiện bảo quản lương thực theo kiến trúc IoT nhiều tầng. Các node cảm biến trong và ngoài kho gửi số liệu không dây về một ESP32 tập trung bằng ESP-NOW. ESP32 chuyển tiếp dữ liệu sang PC Gateway qua cáp USB/Serial. PC Gateway thực hiện xử lý tại biên (Edge AI), lưu đệm khi mất mạng và đồng bộ dữ liệu/sự kiện lên Core IoT Server.

> Phạm vi demo: do giới hạn ngân sách, phần chấp hành như quạt không dùng node riêng. Logic điều khiển quạt được gộp vào node cảm biến nhiệt độ không khí và nhiệt độ lương thực trong kho. Kiến trúc vẫn giữ giao diện lệnh điều khiển để có thể tách thành actuator node ở bản triển khai sau.

## Mục tiêu

- Theo dõi môi trường trong kho và nhiệt độ khối lương thực để nhận biết nguy cơ bảo quản.
- Theo dõi nhiệt độ/độ ẩm môi trường bên ngoài, làm đầu vào đánh giá và điều khiển thông gió.
- Ra quyết định nhanh tại chỗ bằng Edge AI, không phụ thuộc hoàn toàn vào Internet.
- Gửi telemetry, cảnh báo và trạng thái hệ thống đến Core IoT để giám sát tập trung.

## Kiến trúc tổng thể

```mermaid
flowchart LR
    IN[Node trong kho\nNhiệt độ không khí\nNhiệt độ lương thực\nQuạt demo]
    OUT[Node ngoài kho\nNhiệt độ / độ ẩm môi trường]
    HUB[ESP32 ESP-NOW Gateway\nThu thập • đóng gói • chuyển tiếp]
    PC[PC Gateway\nXác thực • chuẩn hóa\nEdge AI • lưu đệm]
    CORE[Core IoT Server\nMQTT/API • CSDL • Dashboard]

    IN -->|ESP-NOW| HUB
    OUT -->|ESP-NOW| HUB
    HUB -->|USB Serial, JSON Lines| PC
    PC -->|MQTT hoặc HTTPS| CORE
    CORE -->|Lệnh/cấu hình| PC
    PC -->|USB Serial| HUB
    HUB -->|ESP-NOW| IN
```

| Thành phần | Vai trò | Kết nối chính |
| --- | --- | --- |
| Node trong kho (`grain_node`) | Đo nhiệt độ không khí, nhiệt độ lương thực; trong demo nhận lệnh điều khiển quạt | ESP-NOW |
| Node ngoài kho (`outdoor_node`) | Đo điều kiện môi trường bên ngoài kho | ESP-NOW |
| ESP32 Gateway (`EspNow_node`) | Nhận/gửi gói ESP-NOW, định tuyến và chuyển tiếp dữ liệu với PC | ESP-NOW, USB Serial |
| PC Gateway (`src/PC_GateWay`) | Xử lý dữ liệu, suy luận Edge AI, lưu cục bộ, đồng bộ Core IoT | Serial, MQTT/HTTPS |
| Core IoT Server | Lưu trữ tập trung, dashboard, cảnh báo và quản trị | MQTT/HTTPS |

## Luồng dữ liệu và điều khiển

1. Mỗi node đo cảm biến theo chu kỳ cấu hình, gắn `node_id`, thời điểm đo và số thứ tự bản tin.
2. Node gửi telemetry đến ESP32 Gateway bằng ESP-NOW.
3. ESP32 Gateway kiểm tra nguồn gửi, bổ sung thông tin gateway nếu cần và phát một dòng JSON qua Serial cho PC Gateway.
4. PC Gateway kiểm tra/chuẩn hóa dữ liệu, ghi hàng đợi cục bộ, chạy luật hoặc mô hình Edge AI để tạo đánh giá rủi ro/cảnh báo.
5. Khi có mạng, PC Gateway gửi telemetry và kết quả phân tích lên Core IoT; khi mất mạng, dữ liệu vẫn nằm trong hàng đợi để gửi bù.
6. Lệnh từ Core IoT hoặc quyết định Edge AI đi theo chiều ngược lại: PC Gateway → Serial → ESP32 Gateway → ESP-NOW → node trong kho. Trong demo, node trong kho thực thi lệnh quạt.

## Hợp đồng truyền thông đề xuất

### ESP-NOW giữa node và ESP32 Gateway

Khung nhị phân cần có phiên bản giao thức, loại gói, `node_id`, `sequence`, dữ liệu cảm biến và checksum/CRC. Giới hạn payload ngắn; không truyền cấu trúc phụ thuộc padding của compiler. ESP32 Gateway cần phản hồi ACK cho các bản tin lệnh và có cơ chế retry giới hạn.

### Serial giữa ESP32 Gateway và PC Gateway

Sử dụng **JSON Lines**: mỗi gói là một đối tượng JSON UTF-8, kết thúc bằng `\n`; tốc độ mặc định 115200 baud. Đây cũng là cách lớp `SerialPC` của PC Gateway đang đọc/ghi.

Ví dụ telemetry:
<<<<<<< HEAD
GrainNode
```json
{
  "type": "telemetry",
  "version": 1,
  "gateway_id": "gw-01",
  "node_id": "grain-01",
  "sequence": 2,
  "timestamp": "2026-12-02T15:10:02Z",
  "data": {
    "temperature": 32.4,
    "humidity": 74.5,
    "temperature_object": 34.1,
    "air_quality": 45.0,
    "fan_status": "OFF"
  }
}
```
OutsideNode : 

```json
{
  "type": "telemetry",
  "version": 1,
  "gateway_id": "gw-01",
  "node_id": "outdoor-01",
  "sequence": 1,
  "timestamp": "2026-12-02T15:10:00Z",
  "data": {
    "temperature_out": 31.5,
    "humidity_out": 68.0
  }
}
```

Ví dụ lệnh điều khiển từ PC Gateway:
```json
{
  "type": "command",
  "version": 1,
  "command_id": "cmd-20261202-a1b2c3",
  "target_node_id": "grain-01",
  "action": "fan.set",
  "parameters": {
    "enabled": true,
    "duration_s": 300
  }
}
```
Giao tiếp ACK 
```json
{
  "type": "command_ack",
  "version": 1,
  "command_id": "cmd-20261202-a1b2c3",
  "target_node_id": "grain-01",
  "status": "acknowledged",
  "timestamp": "2026-12-02T15:10:05Z",
  "message": "Fan turned ON"
}
```
Lệnh từ espNow nhầm update code từ xa :
B1 :  Gửi yêu cầu cập nhật code
``` json
{
  "type": "command",
  "version": 1,
  "command_id": "cmd-20261202-ota01",
  "target_node_id": "grain-01",
  "action": "ota.begin",
  "parameters": {
    "firmware_version": "1.2.0",
    "total_size": 452160,
    "chunk_size": 128,
    "total_chunks": 3533,
    "md5": "d41d8cd98f00b204e9800998ecf8427e"
  }
}
```
Bước 2 :  Gửi từng đoạn cập nhật
```json
{
  "type": "ota_chunk",
  "version": 1,
  "command_id": "cmd-20261202-ota01",
  "target_node_id": "grain-01",
  "index": 0,
  "data": "6QMCAQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA..."
}
```
Bước 3 : Gửi các gói xác nhận
```json
{
  "type": "command_ack",
  "version": 1,
  "command_id": "cmd-20261202-ota01",
  "target_node_id": "grain-01",
  "status": "acknowledged",
  "timestamp": "2026-12-02T15:20:01Z",
  "message": "chunk_0_ok"
}
```
Các bản tin nên có `type`, `version`, `sequence`/`command_id`, `node_id` và thời gian. Gateway phải bỏ qua gói sai định dạng, quá kích thước hoặc trùng sequence; không để log debug lẫn vào luồng JSON Serial.

## Cấu trúc mã nguồn

```text
.
├── src/
│   ├── grain_node/        # Node cảm biến trong kho
│   ├── outdoor_node/      # Node cảm biến ngoài kho
│   ├── EspNow_node/       # ESP32 ESP-NOW Gateway
│   ├── PC_GateWay/        # Ứng dụng PC Gateway
│   └── shared/            # Mã dùng chung cho firmware (dự kiến)
├── include/               # Cấu hình và khai báo giao thức firmware
├── boards/                # Định nghĩa board PlatformIO
└── platformio.ini         # Môi trường build firmware
```

## Trạng thái hiện tại

| Hạng mục | Trạng thái |
| --- | --- |
| Khung build PlatformIO cho `grain_node`, `outdoor_node`, `gateway` | Đã tạo |
| Firmware cảm biến và ESP-NOW | Chưa triển khai trong mã nguồn hiện tại |
| Serial JSON trên PC Gateway | Đã có lớp `app/communication/Serial_client.py` |
| Pipeline, mô hình AI, lưu trữ và cloud client | Đã có cấu trúc thư mục, chưa triển khai |

Tài liệu chi tiết cho PC Gateway: [src/PC_GateWay/README.md](src/PC_GateWay/README.md).

## Hướng phát triển ưu tiên

1. Chốt schema phiên bản 1 cho ESP-NOW và JSON Serial; thêm kiểm thử parser bằng dữ liệu lỗi.
2. Hoàn thiện ESP32 Gateway: registry node, nhận/gửi ESP-NOW, bridge Serial và ACK/retry.
3. Hoàn thiện pipeline PC Gateway: validate → lưu hàng đợi → Edge AI/rule engine → publish/retry.
4. Tích hợp Core IoT qua MQTT có TLS/xác thực; bổ sung giám sát tình trạng gateway/node.
5. Tách actuator thành node riêng khi phần cứng và ngân sách cho phép.
=======
# Smart Warehouse — Nhà kho lương thực thông minh

Hệ thống giám sát điều kiện bảo quản lương thực theo kiến trúc IoT nhiều tầng. Các node cảm biến trong và ngoài kho gửi số liệu không dây về một ESP32 tập trung bằng ESP-NOW. ESP32 chuyển tiếp dữ liệu sang PC Gateway qua cáp USB/Serial. PC Gateway thực hiện xử lý tại biên (Edge AI), lưu đệm khi mất mạng và đồng bộ dữ liệu/sự kiện lên Core IoT Server.

> Phạm vi demo: do giới hạn ngân sách, phần chấp hành như quạt không dùng node riêng. Logic điều khiển quạt được gộp vào node cảm biến nhiệt độ không khí và nhiệt độ lương thực trong kho. Kiến trúc vẫn giữ giao diện lệnh điều khiển để có thể tách thành actuator node ở bản triển khai sau.

## Mục tiêu

- Theo dõi môi trường trong kho và nhiệt độ khối lương thực để nhận biết nguy cơ bảo quản.
- Theo dõi nhiệt độ/độ ẩm môi trường bên ngoài, làm đầu vào đánh giá và điều khiển thông gió.
- Ra quyết định nhanh tại chỗ bằng Edge AI, không phụ thuộc hoàn toàn vào Internet.
- Gửi telemetry, cảnh báo và trạng thái hệ thống đến Core IoT để giám sát tập trung.
## Phân công / Phân việc
| Tên thành viên | Vai trò | Tên nhánh phụ trách |
| --- | --- | --- |
|Phan Quốc Huy     |  Thực hiện tầng vật lý nhánh  | feature/grain-sensors|
|Nguyễn Duy Khánh  |   Thực hiện tầng kết nối + AI tại gateway |feature/espnow-pcGateway|
|Trương Đình Huấn|Xây dựng rule chain - cloud - CoreIoT|feature/coreiot-cloud|
## Kiến trúc tổng thể

```mermaid
flowchart LR
    IN[Node trong kho\nNhiệt độ không khí\nNhiệt độ lương thực\nQuạt demo]
    OUT[Node ngoài kho\nNhiệt độ / độ ẩm môi trường]
    HUB[ESP32 ESP-NOW Gateway\nThu thập • đóng gói • chuyển tiếp]
    PC[PC Gateway\nXác thực • chuẩn hóa\nEdge AI • lưu đệm]
    CORE[Core IoT Server\nMQTT/API • CSDL • Dashboard]

    IN -->|ESP-NOW| HUB
    OUT -->|ESP-NOW| HUB
    HUB -->|USB Serial, JSON Lines| PC
    PC -->|MQTT hoặc HTTPS| CORE
    CORE -->|Lệnh/cấu hình| PC
    PC -->|USB Serial| HUB
    HUB -->|ESP-NOW| IN
```

| Thành phần | Vai trò | Kết nối chính |
| --- | --- | --- |
| Node trong kho (`grain_node`) | Đo nhiệt độ không khí, nhiệt độ lương thực; trong demo nhận lệnh điều khiển quạt | ESP-NOW |
| Node ngoài kho (`outdoor_node`) | Đo điều kiện môi trường bên ngoài kho | ESP-NOW |
| ESP32 Gateway (`EspNow_node`) | Nhận/gửi gói ESP-NOW, định tuyến và chuyển tiếp dữ liệu với PC | ESP-NOW, USB Serial |
| PC Gateway (`src/PC_GateWay`) | Xử lý dữ liệu, suy luận Edge AI, lưu cục bộ, đồng bộ Core IoT | Serial, MQTT/HTTPS |
| Core IoT Server | Lưu trữ tập trung, dashboard, cảnh báo và quản trị | MQTT/HTTPS |

## Luồng dữ liệu và điều khiển

1. Mỗi node đo cảm biến theo chu kỳ cấu hình, gắn `node_id`, thời điểm đo và số thứ tự bản tin.
2. Node gửi telemetry đến ESP32 Gateway bằng ESP-NOW.
3. ESP32 Gateway kiểm tra nguồn gửi, bổ sung thông tin gateway nếu cần và phát một dòng JSON qua Serial cho PC Gateway.
4. PC Gateway kiểm tra/chuẩn hóa dữ liệu, ghi hàng đợi cục bộ, chạy luật hoặc mô hình Edge AI để tạo đánh giá rủi ro/cảnh báo.
5. Khi có mạng, PC Gateway gửi telemetry và kết quả phân tích lên Core IoT; khi mất mạng, dữ liệu vẫn nằm trong hàng đợi để gửi bù.
6. Lệnh từ Core IoT hoặc quyết định Edge AI đi theo chiều ngược lại: PC Gateway → Serial → ESP32 Gateway → ESP-NOW → node trong kho. Trong demo, node trong kho thực thi lệnh quạt.

## Hợp đồng truyền thông đề xuất

### ESP-NOW giữa node và ESP32 Gateway

Khung nhị phân cần có phiên bản giao thức, loại gói, `node_id`, `sequence`, dữ liệu cảm biến và checksum/CRC. Giới hạn payload ngắn; không truyền cấu trúc phụ thuộc padding của compiler. ESP32 Gateway cần phản hồi ACK cho các bản tin lệnh và có cơ chế retry giới hạn.

### Serial giữa ESP32 Gateway và PC Gateway

Sử dụng **JSON Lines**: mỗi gói là một đối tượng JSON UTF-8, kết thúc bằng `\n`; tốc độ mặc định 115200 baud. Đây cũng là cách lớp `SerialPC` của PC Gateway đang đọc/ghi.

Ví dụ telemetry:
=======
>>>>>>> feature/grain-sensors

```json
{
  "type": "telemetry",
  "version": 1,
  "gateway_id": "gw-01",
  "node_id": "grain-01",
  "sequence": 42,
  "timestamp": "2026-12-01T08:30:00Z",
  "data": {
    "air_temperature_c": 29.4,
    "grain_temperature_c": 31.1,
    "air_humidity_pct": 68.0
  }
}
```

Ví dụ lệnh điều khiển từ PC Gateway:

```json
{
  "type": "command",
  "version": 1,
  "command_id": "cmd-20261201-0001",
  "target_node_id": "grain-01",
  "action": "fan.set",
  "parameters": { "enabled": true, "duration_s": 300 }
}
```

Các bản tin nên có `type`, `version`, `sequence`/`command_id`, `node_id` và thời gian. Gateway phải bỏ qua gói sai định dạng, quá kích thước hoặc trùng sequence; không để log debug lẫn vào luồng JSON Serial.

## Cấu trúc mã nguồn

```text
.
├── src/
│   ├── grain_node/        # Node cảm biến trong kho
│   ├── outdoor_node/      # Node cảm biến ngoài kho
│   ├── EspNow_node/       # ESP32 ESP-NOW Gateway
│   ├── PC_GateWay/        # Ứng dụng PC Gateway
│   └── shared/            # Mã dùng chung cho firmware (dự kiến)
├── include/               # Cấu hình và khai báo giao thức firmware
├── boards/                # Định nghĩa board PlatformIO
└── platformio.ini         # Môi trường build firmware
```

## Trạng thái hiện tại

| Hạng mục | Trạng thái |
| --- | --- |
| Khung build PlatformIO cho `grain_node`, `outdoor_node`, `gateway` | Đã tạo |
| Firmware cảm biến và ESP-NOW | Chưa triển khai trong mã nguồn hiện tại |
| Serial JSON trên PC Gateway | Đã có lớp `app/communication/Serial_client.py` |
| Pipeline, mô hình AI, lưu trữ và cloud client | Đã có cấu trúc thư mục, chưa triển khai |

Tài liệu chi tiết cho PC Gateway: [src/PC_GateWay/README.md](src/PC_GateWay/README.md).

## Hướng phát triển ưu tiên

1. Chốt schema phiên bản 1 cho ESP-NOW và JSON Serial; thêm kiểm thử parser bằng dữ liệu lỗi.
2. Hoàn thiện ESP32 Gateway: registry node, nhận/gửi ESP-NOW, bridge Serial và ACK/retry.
3. Hoàn thiện pipeline PC Gateway: validate → lưu hàng đợi → Edge AI/rule engine → publish/retry.
4. Tích hợp Core IoT qua MQTT có TLS/xác thực; bổ sung giám sát tình trạng gateway/node.
5. Tách actuator thành node riêng khi phần cứng và ngân sách cho phép.
<<<<<<< HEAD
>>>>>>> cf746653d9c4ef600bfa876a7eb8a57f4afc5a50
=======
>>>>>>> feature/grain-sensors
