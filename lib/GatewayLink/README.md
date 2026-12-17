# GatewayLink

Module thư viện dùng chung cho các ESP32 node (`grain-01`, `outdoor-01`, …) để giao tiếp hai chiều với `EspNow_node` (Gateway) qua **ESP-NOW**.

---

## 1. Hướng dẫn sử dụng

### Bước 1: Include và khởi tạo đối tượng

```cpp
#include "GatewayLink.h"
#include "protocol.h"

// Truyền nodeId định danh của node (ví dụ Protocol::GRAIN_NODE_ID hoặc Protocol::OUTDOOR_NODE_ID)
GatewayLink gateway(Protocol::GRAIN_NODE_ID);
```

### Bước 2: Khởi động trong `setup()`

```cpp
void setup() {
  Serial.begin(115200);
  if (!gateway.begin()) {
    // Xử lý khi khởi tạo ESP-NOW hoặc đăng ký Gateway peer thất bại
  }
}
```

### Bước 3: Gửi dữ liệu và đọc lệnh trong `loop()`

```cpp
void loop() {
  // 1. Gửi telemetry lên Gateway
  gateway.sendGrainTelemetry(seq, airTemp, airHum, grainTemp, mqRaw, airQualityPpm, fanOn);

  // 2. Đọc lệnh điều khiển quạt (non-blocking)
  Protocol::FanCommandPacket fanCmd{};
  if (gateway.popFanCommand(fanCmd)) {
    // Thực thi bật/tắt quạt theo fanCmd.fanEnabled, fanCmd.duration_s
    gateway.sendAck(fanCmd.commandId, "acknowledged", "fan_updated");
  }
}
```

> **Lưu ý:** Nếu dùng chung với `OtaUpdater`, không cần gọi trực tiếp `popOtaBegin`, `popOtaChunk`, `popOtaEnd` ở `main.cpp` vì `OtaUpdater::poll()` sẽ tự rút các gói OTA từ `gateway`.

---

## 2. Các Interface cung cấp

### Khởi tạo & thông tin node

| Phương thức | Mô tả |
|---|---|
| `explicit GatewayLink(const char *nodeId)` | Khởi tạo link với định danh node (nếu truyền `nullptr` sẽ mặc định `"unknown"`). |
| `bool begin()` | Đặt Wi-Fi ở chế độ `WIFI_STA`, khởi tạo ESP-NOW, đăng ký callback gửi/nhận và add peer `Protocol::GATEWAY_MAC`. Trả về `true` nếu sẵn sàng. |
| `const char *nodeId() const` | Trả về chuỗi `nodeId_` của node hiện tại. |

### Gửi dữ liệu lên Gateway (Uplink)

| Phương thức | Mô tả |
|---|---|
| `bool sendGrainTelemetry(uint32_t seq, float airTemp, float airHum, float grainTemp, uint16_t mqRaw, float airQualityPpm, bool fanOn)` | Đóng gói `Protocol::GrainTelemetryPacket` và gửi lên Gateway. |
| `bool sendOutdoorTelemetry(uint32_t seq, float tempOut, float humOut)` | Đóng gói `Protocol::OutdoorTelemetryPacket` và gửi lên Gateway. |
| `bool sendAck(const char *cmdId, const char *status, const char *message)` | Đóng gói `Protocol::CommandAckPacket` (kèm `nodeId_` của node) để phản hồi trạng thái lệnh (`"acknowledged"`, `"failed"`, …). |
| `template <typename TPacket> bool sendPacket(TPacket &pkt)` | Hàm tổng quát: tự động gọi `Protocol::seal(pkt)` (gán header/checksum) rồi gửi mảng byte qua ESP-NOW. |

### Nhận lệnh từ Gateway (Downlink — Non-blocking)

Mỗi hàm trả về `true` nếu có gói mới chưa đọc và chép dữ liệu ra tham số `out`, trả về `false` nếu chưa có:

| Phương thức | Gói dữ liệu nhận |
|---|---|
| `bool popFanCommand(Protocol::FanCommandPacket &out)` | Lệnh điều khiển quạt (`fan.set`). |
| `bool popOtaBegin(Protocol::OtaBeginPacket &out)` | Lệnh bắt đầu phiên cập nhật OTA (`ota.begin`). |
| `bool popOtaChunk(Protocol::OtaChunkPacket &out)` | Từng mảnh dữ liệu firmware OTA (`ota.chunk`). |
| `bool popOtaEnd(Protocol::OtaEndPacket &out)` | Lệnh kết thúc và xác nhận OTA (`ota.end`). |

---

## 3. Cơ chế hoạt động và triển khai bên trong

1. **Thiết lập kết nối tĩnh tới Gateway (`begin`)**:
   - Đưa Wi-Fi về `WIFI_STA` và `WiFi.disconnect()` để ESP-NOW hoạt động ổn định.
   - Đăng ký 2 callback tĩnh `onDataSent` (in cảnh báo Serial nếu `status != ESP_NOW_SEND_SUCCESS`) và `onDataRecv` (tương thích cả ESP-IDF v4 và v5+ qua `#if ESP_IDF_VERSION_MAJOR >= 5`).
   - Tự động thêm peer theo địa chỉ MAC cố định `Protocol::GATEWAY_MAC` (channel `0`, không mã hóa).

2. **Đệm nhận dạng `PacketSlot<TPacket>` + Spinlock `portMUX_TYPE`**:
   - Bên trong lưu 4 slot riêng biệt: `fanCmdSlot_`, `otaBeginSlot_`, `otaChunkSlot_`, `otaEndSlot_`.
   - Khi callback `onDataRecv` chạy (ngữ cảnh ngắt/task Wi-Fi), `handleReceive()` đọc byte đầu tiên (`PacketType`) để phân loại, sau đó `storeSlot()` gọi `Protocol::tryDecode(raw, len, pkt)` để kiểm tra tính hợp lệ của gói tin trước khi ghi vào slot.
   - Cả `storeSlot()` và `popSlot()` đều khóa vùng găng bằng `portENTER_CRITICAL(&mux_)` / `portEXIT_CRITICAL(&mux_)` nhằm tránh race condition giữa callback ESP-NOW và `loop()` chính.
   - **Đặc điểm lưu ý**: mỗi loại lệnh dùng 1 slot đơn (`ready` flag), nên nếu Gateway gửi dồn dập cùng một loại gói trước khi `loop()` kịp `pop`, gói mới hơn sẽ ghi đè gói cũ chưa đọc.

---

**Tác giả:** Phan Quốc Huy
