# CoreIoT Cloud Configuration — Smart Grain Warehouse

Tài liệu mô tả cấu hình nền tảng **CoreIoT** (Device Profiles, Devices, Telemetry, Dashboard, Rule Chains, Notifications và RPC điều khiển quạt) cho hệ thống giám sát và bảo quản kho lương thực thông minh.

## 1. Các thiết bị và hồ sơ thiết bị đã tạo

### Device Profiles (`exports/device_profiles/`)
| Tên hồ sơ | Loại hồ sơ | Giao thức truyền | Mục đích |
| :--- | :--- | :--- | :--- |
| `PC Gateway` | Default | Default (MQTT/HTTP) | Hồ sơ cho PC Gateway trung gian đồng bộ dữ liệu & nhận RPC |
| `Grain Node` | Default | Default | Hồ sơ cho node cảm biến & điều khiển quạt trong kho lương thực |
| `Outdoor Node` | Default | Default | Hồ sơ cho node cảm biến môi trường ngoài trời |

### Devices (`exports/devices` — cấu hình trên CoreIoT)
| Tên thiết bị | Device Profile | Là Gateway | Vai trò |
| :--- | :--- | :---: | :--- |
| `pc-gateway-01` | `PC Gateway` | Có | Nhận dữ liệu từ ESP32 Gateway, gửi Telemetry lên CoreIoT và nhận lệnh RPC |
| `grain-01` | `Grain Node` | Không | Đại diện nút cảm biến trong kho lương thực |
| `outdoor-01` | `Outdoor Node` | Không | Đại diện nút cảm biến ngoài trời |

## 2. Các Telemetry Key sử dụng

| Telemetry Key | Kiểu dữ liệu | Đơn vị / Giá trị | Ý nghĩa |
| :--- | :--- | :--- | :--- |
| `air_temperature_c` | Float | °C | Nhiệt độ không khí trong kho |
| `grain_temperature_c` | Float | °C | Nhiệt độ khối lương thực |
| `air_humidity_pct` | Float | % | Độ ẩm không khí trong kho |
| `outdoor_temperature_c` | Float | °C | Nhiệt độ ngoài trời |
| `outdoor_humidity_pct` | Float | % | Độ ẩm ngoài trời |
| `mold_risk` | String | `LOW` / `HIGH` | Kết quả đánh giá nguy cơ nấm mốc từ mô hình AI |
| `fan_status` | Boolean | `true` / `false` | Trạng thái hoạt động thực tế của quạt thông gió |
| `node_status` | String | `ONLINE` / `OFFLINE` | Trạng thái kết nối của node cảm biến |

## 3. Dashboard đã xây dựng

- **Tên Dashboard:** `Smart Grain Warehouse` (`exports/dashboards/`)
- **Thiết bị nguồn:** `pc-gateway-01`
- **Các khu vực hiển thị chính:**
  - **Thẻ thông số thời gian thực:** Nhiệt độ không khí trong kho, Nhiệt độ khối lương thực, Độ ẩm trong kho, Độ ẩm ngoài trời, Nhiệt độ ngoài trời, Trạng thái kết nối Node, Nguy cơ nấm mốc và Trạng thái quạt.
  - **Biểu đồ lịch sử:** `Lịch sử nhiệt độ theo thời gian` và `Lịch sử độ ẩm theo thời gian`.
  - **Bảng lịch sử:** `Lịch sử nguy cơ nấm mốc & Điều khiển quạt`.
  - **Điều khiển thiết bị:** Widget Power Button `Điều khiển quạt` gửi lệnh RPC `fan.set` và đồng bộ trạng thái từ key `fan_status`.
  - **Cảnh báo:** Bảng `Alarms` hiển thị trạng thái các cảnh báo phát sinh trong hệ thống.

## 4. Rule Chain và điều kiện kích hoạt

- **Rule Chain xử lý cảnh báo:** `Grain Warehouse Alerts` (`exports/rulechains/`), được kết nối chuyển tiếp từ `Root Rule Chain` khi nhận sự kiện `Post telemetry`.
- **Luồng xử lý:**
  1. `Lưu thông số cảm biến` (Script Transform): Lưu giá trị các trường telemetry hiện tại vào `metadata` để phục vụ hiển thị trong nội dung thông báo.
  2. `Phân nhánh dữ liệu`: Rẽ nhánh dữ liệu `Post telemetry` đến 4 bộ lọc kiểm tra độc lập.
  3. 4 nhánh `create alarm` / `clear alarm` (tự động tạo cảnh báo mức `CRITICAL` khi vượt ngưỡng và tự đóng khi trở về trạng thái an toàn):

| Loại cảnh báo (Alarm Type) | Biến kiểm tra | Điều kiện kích hoạt (Create) | Điều kiện tự đóng (Clear) |
| :--- | :--- | :--- | :--- |
| `High Grain Temperature` | `grain_temperature_c` | Nhiệt độ khối lương thực vượt ngưỡng an toàn *(cập nhật đúng số ngưỡng thực tế)* | Nhiệt độ trở về mức an toàn |
| `High Air Humidity` | `air_humidity_pct` | Độ ẩm trong kho vượt ngưỡng an toàn *(cập nhật đúng số ngưỡng thực tế)* | Độ ẩm trở về mức an toàn |
| `High Mold Risk` | `mold_risk` | `mold_risk == "HIGH"` | `mold_risk != "HIGH"` |
| `Node Disconnected` | `node_status` | `node_status == "OFFLINE"` | `node_status == "ONLINE"` |

  4. `Tạo nội dung thông báo` (Script Transform): Thu nhận sự kiện `Created` từ 4 khối `create alarm`, trích xuất loại cảnh báo, giá trị cảm biến tương ứng, mức độ nghiêm trọng và thời điểm phát sinh theo múi giờ Việt Nam (UTC+7).
  5. `Gửi thông báo cảnh báo` (`send notification`): Chuyển tiếp dữ liệu sang hệ thống Notification Center.

## 5. Cách cấu hình Notification

- **Cơ chế:** Sử dụng node `send notification` trong Rule Chain `Grain Warehouse Alerts` kết hợp Notification Template trên CoreIoT.
- **Mẫu thông báo (Template):** `Cảnh báo kho lương thực` (Loại: `Rule node`, Kênh gửi: `Web`, Người nhận: `Tenant administrators`).
- **Định dạng nội dung thông báo:**
  - **Chủ đề:** `[${alert_severity}] ${alert_type} - ${deviceName}`
  - **Nội dung:**
    ```text
    Thiết bị: ${deviceName}
    Loại cảnh báo: ${alert_type}
    Giá trị cảm biến: ${alert_value}
    Mức độ nghiêm trọng: ${alert_severity}
    Thời điểm phát sinh: ${alert_time}
    ```
- **Minh chứng thực tế:** Lưu trong thư mục `screenshots/notifications/`.

## 6. Cách cấu hình RPC

- **Kênh kết nối MQTT:**
  - Host: `app.coreiot.io` — Port: `1883`
  - Xác thực (Username): `<DEVICE_ACCESS_TOKEN>` (cấp riêng cho `pc-gateway-01`, không lưu trên Git)
  - Topic nhận lệnh RPC từ CoreIoT: `v1/devices/me/rpc/request/+`
  - Topic phản hồi xác nhận RPC (ACK): `v1/devices/me/rpc/response/<request_id>`
  - Topic cập nhật trạng thái quạt sau khi thực thi: `v1/devices/me/telemetry` với payload `{"fan_status": true/false}`
- **Giao thức điều khiển quạt trên Dashboard (`Điều khiển quạt`):**
  - **Method:** `fan.set`
  - **Tham số Bật quạt:** `{"enabled": true, "duration_s": 60}`
  - **Tham số Tắt quạt:** `{"enabled": false, "duration_s": 0}`
  - **Đồng bộ trạng thái hiển thị:** Đọc trực tiếp từ timeseries `fan_status`.

## 7. Hướng dẫn Import lại cấu hình

1. **Import Device Profiles:** Vào **Hồ sơ → Hồ sơ thiết bị → Thêm hồ sơ thiết bị → Nhập hồ sơ thiết bị**, lần lượt nạp 3 file `.json` trong `exports/device_profiles/`.
2. **Tạo Devices:** Vào **Đối tượng quản lý → Thiết bị**, tạo 3 thiết bị `pc-gateway-01` (tích chọn *Là Gateway*), `grain-01`, `outdoor-01` gắn đúng hồ sơ tương ứng và lấy Access Token mới.
3. **Cấu hình Notification Template:** Vào **Trung tâm thông báo → Mẫu → Thêm mẫu**, tạo mẫu `Cảnh báo kho lương thực` theo đúng định dạng ở mục 5.
4. **Import Rule Chain:** Vào **Rule chain → Thêm rule chain → Nhập rule chain**, nạp file `grain_warehouse_alerts.json`. Mở khối `Gửi thông báo cảnh báo` chọn lại mẫu `Cảnh báo kho lương thực` và người nhận `Tenant administrators`, sau đó nối nhánh chuyển tiếp `Post telemetry` từ `Root Rule Chain` sang `Grain Warehouse Alerts`.
5. **Import Dashboard:** Vào **Dashboard → Thêm dashboard → Nhập dashboard**, nạp file `Smart Grain Warehouse.json` trong `exports/dashboards/`. Chỉnh sửa lại nguồn thiết bị (`pc-gateway-01`) cho các widget nếu ID thiết bị thay đổi sau khi import.