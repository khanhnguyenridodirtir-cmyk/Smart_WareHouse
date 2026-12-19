# Smart Warehouse — Nhà kho lương thực thông minh

Hệ thống giám sát và bảo quản lương thực thông minh theo kiến trúc IoT nhiều tầng. Các node cảm biến trong và ngoài kho giao tiếp không dây bằng **ESP-NOW** về **ESP32 Gateway**, chuyển tiếp qua **USB/Serial** lên **PC Gateway**. Tại đây, hệ thống thực hiện xử lý dữ liệu, suy luận **Edge AI**, lưu trữ SQLite, phục vụ **Local Web Dashboard**, đồng thời đồng bộ hai chiều và nạp **OTA** từ xa qua **CoreIoT Cloud** (Gateway MQTT API).

> Phạm vi demo: phần chấp hành (quạt thông gió) được tích hợp trực tiếp trên `grain_node`, vẫn giữ giao thức lệnh tách biệt (`target_node_id`, `action`) để dễ dàng tách thành actuator node độc lập ở phiên bản triển khai thực tế.

### Định hướng & Mô hình kho hướng tới

- **Mô hình kho mục tiêu:** Hệ thống hướng tới **kho bảo quản nông sản / lương thực (lúa, gạo, ngũ cốc) quy mô vừa và nhỏ** chia thành nhiều khu vực/ô chứa (`grain-01`, `grain-02`, ...) kết hợp một trạm đo môi trường ngoài trời dùng chung (`outdoor-01`).
- **Mục tiêu vận hành:** Phòng ngừa hiện tượng ủ nhiệt, tăng độ ẩm cân bằng (EMC) và nấm mốc thông qua giám sát liên tục kết hợp **Edge AI** tại chỗ; chỉ kích hoạt quạt thông gió khi không khí bên ngoài thực sự khô hơn bên trong để bảo toàn chất lượng hạt và tiết kiệm điện năng, đồng thời hỗ trợ mở rộng thêm node kho mới mà không cần đi dây mạng phức tạp.

---

## Mục tiêu & Tính năng chính

- **Giám sát đa điểm trong kho (`grain_node`):** Đo nhiệt độ & độ ẩm không khí (DHT20 - I2C), nhiệt độ khối lương thực (DS18B20 - 1-Wire), chất lượng không khí (MQ-135 - ADC) và điều khiển quạt thông gió.
- **Giám sát môi trường ngoài trời (`outdoor_node`):** Đo nhiệt độ & độ ẩm ngoài trời qua giao tiếp **Modbus RS485** làm tham chiếu kiểm soát thông gió.
- **Truyền thông không dây & cầu nối (`EspNow_node`):** Truyền gói nhị phân `<= 250 bytes` qua **ESP-NOW** hai chiều, cầu nối JSON Lines qua USB/Serial (`115200 baud`).
- **Edge AI & Trọng tài điều khiển (`PC_GateWay`):** Dự đoán nguy cơ nấm mốc (`SAFE`/`WARNING`/`DANGER`), số ngày bảo quản an toàn (`SSL`), tính độ ẩm cân bằng (`EMC`) và độ ẩm tuyệt đối (`AH_in` vs `AH_out`) bằng Random Forest (`scikit-learn`); tự động bật/tắt quạt khi điều kiện ngoài trời khô hơn, kèm trọng tài `AUTO`/`MANUAL` (`DataflowTraffic`) với các mức giữ quyền thủ công `2m / 5m / 25m / 60m`.
- **Đồng bộ hai chiều Local Web & CoreIoT:** Local Web Dashboard (`http://127.0.0.1:8000`) và CoreIoT Cloud (`v1/gateway/*`) đồng bộ tức thời dữ liệu cảm biến, cảnh báo AI, trạng thái quạt, chế độ `AUTO`/`MANUAL` và tiến độ nạp firmware OTA (`ota_progress`, `ota_state`, `ota_chunk`).
- **Cảnh báo thông minh (CoreIoT RuleChain):** Tự động tạo/xóa Alarm và gửi Notification khi quá nhiệt, độ ẩm cao, nguy cơ nấm mốc cao hoặc node mất kết nối.

---

## Kiến trúc tổng thể

```mermaid
flowchart TD
    subgraph T1["Tầng Thiết bị (Cảm biến & Chấp hành)"]
        direction LR
        IN["grain_node\nDHT20 • DS18B20 • MQ-135 • Quạt"]
        OUT["outdoor_node\nModbus RS485"]
    end

    subgraph T2["Tầng Cầu nối Không dây"]
        HUB["EspNow_node\nESP32 Gateway"]
    end

    subgraph T3["Tầng Xử lý Biên (Edge)"]
        direction LR
        PC["PC_GateWay\nPipeline • SQLite • Edge AI • OTA"]
        WEB["Local Web Dashboard\nFastAPI + WebSocket"]
        PC <-->|HTTP / WebSocket| WEB
    end

    subgraph T4["Tầng Cloud"]
        CORE["CoreIoT Cloud\nDashboard • RuleChain • Notification"]
    end

    IN <-->|ESP-NOW Telemetry / Command / OTA| HUB
    OUT -->|ESP-NOW Telemetry| HUB
    HUB <-->|USB Serial - JSON Lines| PC
    PC <-->|MQTT Gateway API v1/gateway/*| CORE
```

| Thành phần | Vai trò | Kết nối chính |
| --- | --- | --- |
| Node trong kho (`grain_node`) | Đo không khí, nhiệt độ hạt, khí MQ-135; điều khiển relay quạt; nhận OTA | ESP-NOW |
| Node ngoài kho (`outdoor_node`) | Đọc cảm biến nhiệt độ/độ ẩm ngoài trời qua Modbus RS485 | RS485, ESP-NOW |
| ESP32 Gateway (`EspNow_node`) | Thu/phát gói ESP-NOW, quản lý trạng thái online/offline, cầu nối Serial | ESP-NOW, USB Serial |
| PC Gateway (`src/PC_GateWay`) | Validate, SQLite, Edge AI, Local Web Dashboard, OTA Manager, CoreIoT CUC | Serial, HTTP/WS, MQTT |
| CoreIoT Cloud (`src/CoreIoT`) | Dashboard đa kho, RuleChain cảnh báo, Notification, RPC điều khiển & OTA | MQTT Gateway API |

---

## Hình ảnh phần cứng thực tế

<table>
  <tr>
    <td align="center">
      <img src="doc/image/Ảnh_1_grain_node.jpg" alt="Grain Node 1" width="260" /><br />
      <b>Grain Node (Góc 1)</b>
    </td>
    <td align="center">
      <img src="doc/image/Ảnh_2_grain_node.jpg" alt="Grain Node 2" width="260" /><br />
      <b>Grain Node (Góc 2)</b>
    </td>
    <td align="center">
      <img src="doc/image/Ảnh_3_grain_node.jpg" alt="Grain Node 3" width="260" /><br />
      <b>Grain Node (Góc 3)</b>
    </td>
  </tr>
  <tr>
    <td align="center">
      <img src="doc/image/Ảnh_outdoor_node.jpg" alt="Outdoor Node" width="260" /><br />
      <b>Outdoor Node (Modbus RS485)</b>
    </td>
    <td align="center">
      <img src="doc/image/Ảnh_espnow_node.jpg" alt="ESP-NOW Gateway Node" width="260" /><br />
      <b>ESP32 Gateway (EspNow_node)</b>
    </td>
    <td></td>
  </tr>
</table>

---

## Hợp đồng truyền thông (Serial JSON Lines)

Giao tiếp giữa **ESP32 Gateway** và **PC Gateway** sử dụng **JSON Lines** (mỗi bản tin một dòng UTF-8 kết thúc bằng `\n`, `115200 baud`).

### Telemetry từ Node

`grain_node`:
```json
{
  "type": "telemetry",
  "version": 1,
  "gateway_id": "gw-01",
  "node_id": "grain-01",
  "sequence": 4,
  "timestamp": "2026-12-03T00:02:41Z",
  "data": {
    "temperature": 29.67,
    "humidity": 42.18,
    "temperature_object": 30.1,
    "air_quality": 403.0,
    "fan_status": "OFF"
  }
}
```

`outdoor_node`:
```json
{
  "type": "telemetry",
  "version": 1,
  "gateway_id": "gw-01",
  "node_id": "outdoor-01",
  "sequence": 1,
  "timestamp": "2026-12-03T00:02:40Z",
  "data": {
    "temperature_out": 31.5,
    "humidity_out": 68.0
  }
}
```

### Lệnh điều khiển quạt & ACK

```json
{
  "type": "command",
  "version": 1,
  "command_id": "cmd-20261208-a1b2c3",
  "target_node_id": "grain-01",
  "action": "fan.set",
  "parameters": {
    "enabled": true,
    "duration_s": 300
  }
}
```

```json
{
  "type": "command_ack",
  "version": 1,
  "command_id": "cmd-20261208-a1b2c3",
  "target_node_id": "grain-01",
  "status": "acknowledged",
  "timestamp": "2026-12-08T15:10:05Z",
  "message": "Fan turned ON"
}
```

### Nạp OTA qua Serial → ESP-NOW (`192 bytes/chunk`)

1. Khởi tạo (`ota.begin`):
```json
{
  "type": "command",
  "version": 1,
  "command_id": "cmd-20261208-ota01",
  "target_node_id": "grain-01",
  "action": "ota.begin",
  "parameters": {
    "size": 720656,
    "chunks": 3754,
    "md5": "3eec4f7d3b2af82f31278a4e7f1a9d60"
  }
}
```
2. Gửi từng mảnh (`ota.chunk`, dữ liệu `d` mã hóa Base64):
```json
{
  "type": "command",
  "version": 1,
  "command_id": "cmd-20261208-ota02",
  "target_node_id": "grain-01",
  "action": "ota.chunk",
  "parameters": {
    "i": 0,
    "d": "6QUCP7R4N0DuAAAACQAAAAD//wAAAAAB..."
  }
}
```
3. Kết thúc & kiểm tra MD5 (`ota.end`): gửi `action: "ota.end"` với `parameters: {"md5": "..."}` sau khi toàn bộ chunk nhận được ACK.

---

## Cấu trúc mã nguồn

```text
.
├── src/
│   ├── grain_node/        # Firmware node kho (DHT20, DS18B20, MQ-135, Relay, OTA)
│   ├── outdoor_node/      # Firmware node ngoài trời (Modbus RS485)
│   ├── EspNow_node/       # Firmware ESP32 Gateway (ESP-NOW <-> Serial)
│   ├── PC_GateWay/        # Ứng dụng Edge Gateway (Python, AI, Local Web, CoreIoT, OTA)
│   ├── CoreIoT/           # Exports Dashboard, Device Profiles, RuleChain & hướng dẫn CoreIoT
│   └── shared/            # Mã dùng chung cho firmware
├── include/               # Cấu hình chân (Board_Pins.h) và khung gói ESP-NOW (protocol.h)
├── boards/                # Định nghĩa board YoloUNO (ESP32-S3) cho PlatformIO
└── platformio.ini         # Cấu hình build 3 môi trường: grain_node, outdoor_node, gateway
```

---

## Trạng thái triển khai

| Hạng mục | Trạng thái | Tài liệu chi tiết |
| --- | --- | --- |
| Firmware `grain_node`, `outdoor_node`, `EspNow_node` | Đã triển khai | [platformio.ini](platformio.ini), [include/protocol.h](include/protocol.h) |
| PC Gateway (Pipeline, SQLite, Edge AI, Local Web, OTA) | Đã triển khai | [src/PC_GateWay/README.md](src/PC_GateWay/README.md) |
| CoreIoT Cloud (Gateway MQTT API, Dashboard, RuleChain, RPC 2 chiều) | Đã triển khai | [src/CoreIoT/Readme.md](src/CoreIoT/Readme.md) |

---

## Hướng dẫn build & chạy nhanh

### 1. Build & nạp firmware (PlatformIO)

```powershell
pio run -e grain_node -t upload
pio run -e outdoor_node -t upload
pio run -e gateway -t upload
```

### 2. Cấu hình & chạy PC Gateway

1. Di chuyển vào thư mục `PC_GateWay`, tạo và bật môi trường ảo Python:

```powershell
cd src\PC_GateWay
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

*(Nếu PowerShell báo lỗi chặn script, chạy `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` một lần, hoặc không cần bật môi trường mà gọi thẳng `.\.venv\Scripts\python.exe` ở các bước dưới.)*

2. Cài đặt thư viện và tạo file `.env` từ file mẫu:

```powershell
pip install -r requirements.txt
copy .env.example .env
```

Mở `src\PC_GateWay\.env` và điền `COREIOT_ACCESS_TOKEN` của Gateway trên `app.coreiot.io` *(có thể để trống nếu chỉ chạy Local Web Dashboard offline)*; `SERIAL_PORT` để `auto` (tự dò cổng USB ESP32) hoặc chỉ định rõ `COM3`.

3. (Nếu chưa có file model `.pkl` trong `data/models/`) Train mô hình Edge AI:

```powershell
python -m scripts.train_ai_model
```

4. Khởi chạy PC Gateway:

```powershell
python -m app.main
```

*(Hoặc chạy nhanh không cần kích hoạt môi trường: `.\.venv\Scripts\python.exe -m app.main`)*

5. Mở Local Web Dashboard tại `http://127.0.0.1:8000` hoặc theo dõi trực tiếp trên CoreIoT Dashboard.

> **Chạy bằng Docker (cô lập môi trường):** Nếu muốn chạy `PC_GateWay` bằng Docker mà không cần cài Python/thư viện thủ công, hãy chuyển sang nhánh `docker` (`git checkout docker`) và làm theo hướng dẫn trong `Readme.md` của nhánh đó.

### 3. Kiểm thử & Đo đạc (`PC_GateWay`)

- **Chạy kiểm thử tự động (`unittest`):**
  ```powershell
  python -m unittest tests/test_unit_ai.py tests/test_unit_processing.py tests/test_unit_core.py tests/test_unit_storage.py tests/test_unit_dashboard_transform.py tests/test_unit_test_runner.py tests/test_coreiot_gateway.py tests/test_node_registry.py -v
  ```
- **Đo đạc thực nghiệm & lọc log (`test_runner.py`, đánh giá AI):** Chuyển sang nhánh `RUN_MAKE_DATA` (`git checkout RUN_MAKE_DATA`) và xem hướng dẫn chi tiết các bài đo Test 1 → Test 5 trong `Readme.md` của nhánh đó.

---

## Nhóm tác giả & Phân công nhiệm vụ

| Thành viên | Vai trò & Nhiệm vụ chính |
| --- | --- |
| **Phan Quốc Huy** | Xử lý phần cứng, phát triển firmware các node cảm biến (`grain_node`, `outdoor_node`), truyền thông không dây ESP-NOW (`EspNow_node`) và cơ chế cập nhật OTA trên thiết bị. |
| **Nguyễn Duy Khánh** | Thiết kế và phát triển `PC_GateWay`, xây dựng pipeline xử lý/lưu trữ, giao tiếp với `EspNow_node` qua cáp USB/Serial và kết nối với CoreIoT Cloud. |
| **Trương Đình Huấn** | Triển khai nền tảng CoreIoT (Dashboard, RuleChain, Notification), hỗ trợ thiết kế Local Dashboard và đồng bộ hai chiều giữa hai Dashboard. |
