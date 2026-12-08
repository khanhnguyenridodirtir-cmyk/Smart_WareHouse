# PC Gateway – Smart Grain Warehouse

## 1. Giới thiệu

**PC Gateway** là thành phần xử lý tại biên (Edge Gateway) của hệ thống **Smart Grain Warehouse**. Đây là lớp trung gian kết nối giữa **ESP32 Gateway** (qua USB/Serial) và nền tảng **CoreIoT Cloud** (qua MQTT Gateway API), chịu trách nhiệm tiếp nhận, xử lý, phân tích AI, điều khiển quạt thông gió, nạp OTA và đồng bộ dữ liệu hai chiều với cả **Local Web Dashboard** lẫn **CoreIoT**.

Các chức năng chính đang triển khai:

- **Data Acquisition & Serial Ownership:** Tiếp nhận telemetry và ACK dạng JSON Lines từ ESP32 Gateway qua USB/Serial (`SerialPC`).
- **Data Processing Pipeline:** Giải mã, kiểm tra schema/version, chuẩn hóa, khử trùng lặp và ánh xạ dữ liệu sang Pydantic models (`telemetry`, `command`, `response`).
- **Local Storage:** Lưu trữ lịch sử telemetry và nhật ký lệnh/ACK vào SQLite (`data/granary.db`).
- **Edge AI & Fan Control:** Dự đoán nguy cơ nấm mốc (`mold_risk`: `SAFE`/`WARNING`/`DANGER`), số ngày bảo quản an toàn (`ssl_days`), độ ẩm cân bằng (`EMC`) và độ ẩm tuyệt đối (`AH_in`, `AH_out`) bằng mô hình Random Forest (`mold_classifier.pkl`, `ssl_regressor.pkl`) kết hợp lớp bảo vệ quá nhiệt; tự động quyết định bật/tắt quạt thông gió.
- **Manual/Auto Arbitration (`DataflowTraffic`):** Trọng tài phân quyền giữa người dùng (Local Web / CoreIoT RPC) và AI với cơ chế giữ quyền `MANUAL` có đếm ngược (các mức `2 phút`, `5 phút`, `25 phút`, `60 phút`) và tự động trả về `AUTO` khi hết giờ.
- **Local Web Dashboard:** Giao diện web thời gian thực (FastAPI + WebSocket tại `http://127.0.0.1:8000`) hỗ trợ nhiều kho (`grain-*`), biểu đồ lịch sử, điều khiển quạt, giả lập AI, đăng ký/xóa kho và nạp OTA.
- **CoreIoT Cloud Synchronization (Gateway MQTT API):** Kết nối `app.coreiot.io` qua `v1/gateway/*`, tự động khai báo thiết bị con (`v1/gateway/connect`), đẩy telemetry theo từng kho (`v1/gateway/telemetry`), xử lý RPC 2 chiều (`v1/gateway/rpc`: `fan.set`, `mode.set`, `ota.start`) và đồng bộ tức thời với Local Dashboard.
- **OTA Firmware Manager:** Nạp firmware `.bin` không chặn theo cơ chế Stop-and-Wait (`192 bytes/chunk`) qua Serial → ESP-NOW từ file cục bộ hoặc URL `http/https`, đồng thời đẩy tiến độ (`ota_progress`, `ota_state`, `ota_chunk`) lên cả Local Web và CoreIoT.

---

## 2. Kiến trúc thư mục

```text
PC_GateWay/
├── app/
│   ├── main.py                        # Khởi tạo hệ thống, vòng lặp Serial, HealthMonitor, OTA & CoreIoT
│   ├── ai/
│   │   ├── controller.py              # Điều phối dự đoán AI, safety guard & quyết định bật/tắt quạt
│   │   ├── feature_extractor.py       # Tính EMC, AH và trích xuất vector đặc trưng
│   │   ├── predictor.py               # Nạp model .pkl và suy luận nguy cơ nấm mốc / SSL
│   │   └── state_cache.py             # Cache trạng thái node kho, outdoor-01 & chế độ giả lập
│   ├── cloud/
│   │   ├── cloud_core_iot.py          # MQTT client (paho-mqtt) kết nối CoreIoT, reconnect bất đồng bộ
│   │   ├── core_iot_cuc.py            # Điều phối Gateway API (connect, telemetry, OTA progress, manual timer)
│   │   ├── command_rpc.py             # Xử lý RPC từ CoreIoT (fan.set, mode.set, ota.start) & trả ACK
│   │   └── data_transform.py          # Chuẩn hóa payload v1/gateway/* và parse RPC
│   ├── communication/
│   │   └── serial_client.py           # Đọc/ghi JSON Lines qua cổng Serial (COM)
│   ├── config/
│   │   ├── __init__.py
│   │   └── setting.py                 # Đọc biến môi trường .env (Serial, CoreIoT, OTA, Retry)
│   ├── core/
│   │   ├── command_manager.py         # Quản lý hàng đợi lệnh, retry & đối chiếu ACK
│   │   ├── dataflow_traffic.py        # Trọng tài phân quyền AUTO / MANUAL giữa người dùng và AI
│   │   ├── dispatcher.py              # Event bus nội bộ (telemetry_received, ai_evaluated, ...)
│   │   ├── health_monitor.py          # Theo dõi trạng thái ONLINE/OFFLINE của các node
│   │   ├── hooks.py                   # Hook mở rộng cho pipeline
│   │   └── pipeline.py                # Luồng xử lý gói tin vào -> lưu DB -> dispatch sự kiện
│   ├── dashboard/
│   │   ├── dashboard_cuc.py           # Kết nối Local Dashboard với Dispatcher & CoreIoT_CUC
│   │   ├── dashboard_command.py       # Xử lý thao tác từ Local Web (quạt, giả lập AI, OTA, quản lý node)
│   │   ├── dashboard_server.py        # HTTP + WebSocket server (FastAPI / Uvicorn)
│   │   ├── dashboard_transform.py     # Quản lý danh sách kho động, lịch sử biểu đồ & nhật ký lệnh
│   │   └── static/                    # Giao diện web (index.html, app.js, styles.css)
│   ├── models/
│   │   ├── ai_result.py
│   │   ├── base.py
│   │   ├── command.py
│   │   ├── response.py
│   │   └── telemetry.py
│   ├── ota/
│   │   └── ota_manager.py             # Quản lý tiến trình nạp OTA (ota.begin / ota.chunk / ota.end)
│   ├── processing/
│   │   ├── decoder.py
│   │   ├── deduplicator.py
│   │   ├── mapper.py
│   │   ├── normalizer.py
│   │   └── validator.py
│   └── storage/
│       ├── command_repository.py      # Lưu lệnh & ACK vào SQLite
│       ├── database.py                # Khởi tạo kết nối & bảng SQLite
│       └── telemetry_repository.py    # Lưu & truy vấn telemetry
├── data/
│   ├── firmware/                      # Thư mục lưu file .bin phục vụ OTA
│   ├── models/                        # Model AI đã huấn luyện (mold_classifier.pkl, ssl_regressor.pkl)
│   └── granary.db                     # CSDL SQLite runtime (không commit dữ liệu runtime)
├── scripts/
│   └── train_ai_model.py              # Script sinh dữ liệu ASABE/FAO & huấn luyện lại model AI
├── tests/
│   ├── test_coreiot_gateway.py        # Unit test Gateway MQTT API, RPC, OTA progress & đồng bộ 2 chiều
│   ├── test_ota_virtual.py            # Kiểm thử luồng OTA giả lập với ESP32 Bridge ảo
│   └── ...                            # Các test cho AI, database, mapper, processing, health_monitor
├── .env                               # Biến môi trường thực tế (không commit lên Git)
├── requirements.txt
└── README.md
```

---

## 3. Giao thức & Đồng bộ CoreIoT (Gateway MQTT API)

`PC_GateWay` kết nối lên CoreIoT bằng Access Token của Gateway (`pc-gateway-01`) qua bộ topic trong `.env` / `app/config/setting.py`:

- **`v1/gateway/connect`**: Tự động khai báo node con lần đầu trong phiên MQTT:
  - Kho lương thực (`grain-*`): `{"device": "<node_id>", "type": "Grain Node"}`
  - Trạm ngoài trời (`outdoor-*`): `{"device": "outdoor-01", "type": "Outdoor Station"}`
- **`v1/gateway/telemetry`**: Đẩy dữ liệu dạng `{"<device>": [{"ts": <epoch_ms>, "values": {...}}]}`:
  - **Grain Node:** `air_temperature_c`, `grain_temperature_c`, `air_humidity_pct`, `air_quality_ppm`, `mold_risk` (`LOW`/`MEDIUM`/`HIGH`), `fan_status`, `node_status` (`ONLINE`/`OFFLINE`), `control_mode` (`AUTO`/`MANUAL`), và tiến độ OTA (`ota_progress`, `ota_state`, `ota_chunk`).
  - **Outdoor Station:** `outdoor_temperature_c`, `outdoor_humidity_pct`.
- **`v1/gateway/rpc`**: Nhận và phản hồi ACK cho các lệnh theo từng node:
  - `fan.set`: Bật/tắt quạt (`enabled`, `duration_s`).
  - `mode.set`: Chuyển `AUTO` / `MANUAL` với thời gian giữ (`duration_s`, mặc định `120s`).
  - `ota.start`: Kích hoạt nạp OTA từ đường dẫn cục bộ trên PC Gateway, URL `http/https`, hoặc dữ liệu base64.

---

## 4. Cài đặt, Vận hành và Kiểm thử

### 4.1. Cấu hình `.env`

Tạo file `.env` tại `src/PC_GateWay/.env` (không đưa token thật lên Git):

```env
COREIOT_HOST=app.coreiot.io
COREIOT_PORT=1883
COREIOT_ACCESS_TOKEN=<GATEWAY_ACCESS_TOKEN>

GATEWAY_CONNECT_TOPIC="v1/gateway/connect"
GATEWAY_DISCONNECT_TOPIC="v1/gateway/disconnect"
GATEWAY_ATTRIBUTES_TOPIC="v1/gateway/attributes"
TELEMETRY_TOPIC="v1/gateway/telemetry"
GATEWAY_RPC_TOPIC="v1/gateway/rpc"
RPC_REQUEST_TOPIC="v1/devices/me/rpc/request/+"
RPC_RESPONSE_PREFIX="v1/devices/me/rpc/response"

SERIAL_PORT=COM3
SERIAL_BAUDRATE=115200
PROTOCOL_VERSION=1
SERIAL_TIMEOUT=1
MAX_LINE_SIZE=1024
```

### 4.2. Tạo môi trường, cài thư viện và chạy PC Gateway

Thực hiện trong thư mục `src/PC_GateWay`:

1. **Tạo & kích hoạt môi trường ảo (Windows PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```
*(Nếu PowerShell chặn chạy script, chạy `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` hoặc bỏ qua bước `Activate.ps1` và gọi trực tiếp `.\.venv\Scripts\python.exe` ở các lệnh dưới.)*

2. **Cài thư viện & tạo `.env` từ file mẫu:**
```powershell
pip install -r requirements.txt
copy .env.example .env
```
Sau đó mở `.env` và điền `COREIOT_ACCESS_TOKEN` + `SERIAL_PORT` đúng với máy của bạn.

3. **Chạy chương trình:**
```powershell
python -m app.main
```
*(Hoặc chạy trực tiếp không cần kích hoạt môi trường: `.\.venv\Scripts\python.exe -m app.main`)*

Sau khi khởi chạy:
- **Local Web Dashboard:** mở `http://127.0.0.1:8000` trên trình duyệt.
- **Lệnh CLI nhanh trên terminal:** `ota`, `sim on`, `sim off`.

### 4.3. Huấn luyện lại model AI (tùy chọn)

```powershell
python -m scripts.train_ai_model
```

### 4.4. Chạy kiểm thử

```powershell
python -m unittest tests/test_coreiot_gateway.py -v
python tests/test_ota_virtual.py
```

---

## 5. Quy ước lập trình & Logging

- **Đặt tên (PEP 8):** Thư mục/file/hàm/biến dùng `snake_case`, class dùng `PascalCase`, hằng số dùng `UPPER_SNAKE_CASE`.
- **Tách biệt trách nhiệm:** Module `processing/` không tự ghi DB hay gửi Serial; `ai/` không phụ thuộc trực tiếp vào Serial hoặc Cloud; mọi sự kiện giao tiếp qua `Dispatcher` và Pydantic models trong `models/`.
- **Logging:** Dùng module `logging` chuẩn của Python; điều chỉnh mức log `DEBUG` / `INFO` qua cờ `DEBUG_MODE` trong [setting.py](file:///d:/EmberdedCoding/Smart_WareHouse/src/PC_GateWay/app/config/setting.py#L27).
