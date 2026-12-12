# CoreIoT Cloud Configuration — Smart Grain Warehouse

Tài liệu mô tả cấu hình nền tảng **CoreIoT** (Device Profiles, Devices, Telemetry, Dashboard, Custom Widget OTA, Rule Chains, Notifications và điều khiển RPC) cho hệ thống giám sát và bảo quản kho lương thực thông minh.

## Cấu trúc thư mục

```text
src/CoreIoT/
├── exports/
│   ├── dashboards/
│   │   ├── ota_firmware_panel.json       # Custom Control Widget nạp firmware OTA
│   │   └── smart_grain_warehouse.json    # Dashboard chính Smart Grain Warehouse
│   ├── device_profiles/
│   │   ├── grain_node.json               # Hồ sơ thiết bị Grain Node
│   │   ├── outdoor_node.json             # Hồ sơ thiết bị Outdoor Node
│   │   └── pc_gateway.json               # Hồ sơ thiết bị PC Gateway
│   └── rulechains/
│       └── grain_warehouse_alerts.json   # Rule Chain xử lý cảnh báo kho lương thực
├── screenshots/
│   ├── dashboard/                        # Ảnh chụp giao diện, thiết bị, telemetry và RPC
│   ├── notifications/                    # Ảnh chụp cấu hình và lịch sử cảnh báo/thông báo
│   └── rulechain/                        # Ảnh chụp sơ đồ luồng xử lý Rule Chain
└── Readme.md
```

---

## 1. Các thiết bị và hồ sơ thiết bị đã tạo

### Device Profiles (`exports/device_profiles/`)

| Tên hồ sơ | Loại hồ sơ | Giao thức truyền | Mục đích |
| :--- | :--- | :--- | :--- |
| `PC Gateway` | Default | Default (MQTT/HTTP) | Hồ sơ cho PC Gateway trung gian đồng bộ dữ liệu & nhận RPC |
| `Grain Node` | Default | Default | Hồ sơ cho các node cảm biến & điều khiển quạt trong kho lương thực |
| `Outdoor Node` | Default | Default | Hồ sơ cho node cảm biến môi trường ngoài trời |

### Devices (cấu hình trên CoreIoT)

| Tên thiết bị | Device Profile | Là Gateway | Vai trò |
| :--- | :--- | :---: | :--- |
| `pc-gateway-01` | `PC Gateway` | Có | Nhận dữ liệu từ ESP32 Gateway, gửi Telemetry lên CoreIoT và nhận lệnh RPC |
| `grain-01` | `Grain Node` | Không | Nút cảm biến & điều khiển quạt khu vực kho 1 |
| `grain-02` | `Grain Node` | Không | Nút cảm biến & điều khiển quạt khu vực kho 2 |
| `outdoor-01` | `Outdoor Node` | Không | Nút cảm biến môi trường ngoài trời |

---

## 2. Dashboard, Telemetry & Điều khiển RPC

File Dashboard: `exports/dashboards/smart_grain_warehouse.json`

### Các nhóm thành phần chính trên giao diện
1. **Giám sát môi trường & biểu đồ thời gian thực:** Hiển thị nhiệt độ, độ ẩm khối lương thực (`grain-01`, `grain-02`) và môi trường bên ngoài (`outdoor-01`) đồng bộ qua `pc-gateway-01`.
2. **Thẻ trạng thái thiết bị (Node Status Cards):** Hiển thị trực quan `ONLINE` / `OFFLINE` cho các node qua các Telemetry key trạng thái tương ứng (`grain_01_status`, `outdoor_01_status`, ...).
3. **Điều khiển chế độ Manual / Auto:**
   - Công tắc chuyển chế độ hoạt động (Manual 120s / Auto), đồng bộ trạng thái qua Telemetry key `control_mode`.
   - Gửi lệnh RPC hai chiều với method **`mode.set`** (có kiểm tra hợp lệ tham số).
4. **Điều khiển quạt:** Gửi lệnh RPC bật/tắt quạt tới `pc-gateway-01` để chuyển tiếp xuống node.
5. **Nạp Firmware từ xa (OTA Firmware Panel):**
   - Custom Control Widget lưu tại `exports/dashboards/ota_firmware_panel.json`, hỗ trợ nạp OTA cho cả node trong kho và ngoài trời, đồng bộ tiến trình qua các key `ota_progress`, `ota_state`, `ota_chunk`.
   - Gửi lệnh RPC với method **`ota.start`** kèm payload JSON:
     ```json
     {
       "node_id": "grain-01",
       "firmware_source": "<đường dẫn hoặc URL file .bin>"
     }
     ```

---

## 3. Rule Chain & Notifications (`exports/rulechains/`)

- **`grain_warehouse_alerts.json`**: Xử lý dữ liệu telemetry từ các node, kiểm tra ngưỡng bất thường về nhiệt độ hạt, độ ẩm cao, nguy cơ nấm mốc, mất kết nối và nhiệt độ môi trường, tự động tạo/xóa cảnh báo (Alarms) và gửi thông báo (Notifications) trên CoreIoT.

---

## 4. Hướng dẫn Import lên CoreIoT

Để tránh lỗi trống khung nạp OTA khi khôi phục Dashboard, thực hiện đúng theo thứ tự sau:

1. **Import Device Profiles:** Vào **Hồ sơ → Hồ sơ thiết bị**, import 3 file trong `exports/device_profiles/`.
2. **Tạo Devices:** Tạo 4 thiết bị `pc-gateway-01` (tích chọn *Là Gateway*), `grain-01`, `grain-02`, `outdoor-01` gắn với đúng hồ sơ tương ứng.
3. **Import Rule Chain:** Vào **Rule chain**, import `exports/rulechains/grain_warehouse_alerts.json`.
4. **Import Custom Widget OTA (bắt buộc làm trước bước 5):** Chuyển giao diện sang chế độ **Nâng cao**, vào **Tài nguyên → Thư viện widget → tab Widget**, import file `exports/dashboards/ota_firmware_panel.json`.
5. **Import Dashboard:** Vào **Bảng điều khiển**, import file `exports/dashboards/smart_grain_warehouse.json` và gán lại Entity Alias tương ứng.

---

## 5. Ảnh chụp minh họa (`screenshots/`)

### Danh sách thiết bị & Telemetry (`screenshots/dashboard/`)
![Các thiết bị quản lý](screenshots/dashboard/Các%20thiết%20bị%20quản%20lý.jpg)
![Telemetry của pc-gateway-01](screenshots/dashboard/Telemetry%20của%20pc-gateway-01.jpg)

### Giao diện Dashboard Smart Grain Warehouse (`screenshots/dashboard/`)
![Dashboard 1](screenshots/dashboard/Dashboard1.jpg)
![Dashboard 2](screenshots/dashboard/Dashboard2.jpg)
![Dashboard 3](screenshots/dashboard/Dashboard3.jpg)
![Dashboard 4](screenshots/dashboard/Dashboard4.jpg)

### Kiểm thử điều khiển quạt qua RPC (`screenshots/dashboard/`)
![Test open Fan](screenshots/dashboard/Test%20open%20Fan.jpg)

### Sơ đồ Rule Chain (`screenshots/rulechain/`)
![Sơ đồ Rule Chain](screenshots/rulechain/Sơ%20đồ%20rulechain.jpg)

### Cảnh báo & Thông báo (`screenshots/notifications/`)
![Alarm](screenshots/notifications/Alarm.jpg)
![Cảnh báo](screenshots/notifications/Cảnh%20báo.jpg)
![Kiểm thử cảnh báo](screenshots/notifications/test.jpg)