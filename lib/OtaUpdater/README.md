# OtaUpdater

Module cập nhật firmware từ xa (**OTA over ESP-NOW**) cho các ESP32 node. Module này nhận các gói tin OTA từ `GatewayLink`, ghi trực tiếp vào phân vùng OTA trong Flash bằng thư viện `<Update.h>` của ESP32, xác thực MD5, phản hồi ACK từng bước và tự khởi động lại chip khi hoàn tất.

---

## 1. Hướng dẫn sử dụng

### Bước 1: Include và khởi tạo cùng `GatewayLink`

```cpp
#include "GatewayLink.h"
#include "OtaUpdater.h"
#include "protocol.h"

GatewayLink gateway(Protocol::GRAIN_NODE_ID);
OtaUpdater  ota(gateway);
```

### Bước 2: Gọi `poll()` liên tục trong `loop()`

```cpp
void loop() {
  // Ưu tiên xử lý OTA
  ota.poll();

  // Có thể tạm dừng đọc cảm biến hoặc tác vụ nặng khi đang nạp OTA
  if (ota.isBusy()) {
    return;
  }

  // Các tác vụ bình thường của node (đọc cảm biến, gửi telemetry, ...)
}
```

> **Lưu ý:** Trong quá trình nạp OTA (`ota.isBusy() == true`), nên hạn chế các tác vụ chiếm CPU/blocking lâu (như `delay()` dài hoặc đọc cảm biến chậm) để `ota.poll()` kịp rút `ota.chunk` từ `GatewayLink` trước khi chunk kế tiếp tới.

---

## 2. Các Interface cung cấp

| Thành phần | Mô tả |
|---|---|
| `explicit OtaUpdater(GatewayLink &gateway)` | Khởi tạo bộ nạp OTA, gắn tham chiếu tới `GatewayLink` để nhận gói OTA và gửi ACK ngược về Gateway. |
| `void poll()` | Hàm chạy non-blocking trong `loop()`. Kiểm tra bộ đếm chờ restart (nếu đã nạp xong), hoặc lần lượt lấy và xử lý `OtaBeginPacket`, `OtaChunkPacket`, `OtaEndPacket` từ `gateway_`. |
| `bool isBusy() const` | Trả về `true` nếu đang trong phiên nạp OTA (`inProgress_`) hoặc đang đếm ngược chờ khởi động lại (`restartPending_`). Dùng để node tạm hoãn các tác vụ khác khi đang cập nhật firmware. |

---

## 3. Cơ chế hoạt động và triển khai bên trong

### Vòng đời một phiên OTA (4 giai đoạn)

1. **Bắt đầu phiên (`handleBegin`)**:
   - Nếu trước đó có phiên OTA dở dang (`inProgress_ == true`), gọi `Update.abort()` để dọn sạch trạng thái cũ.
   - Lưu `totalChunks_`, đặt `expectedIndex_ = 0`.
   - Nếu `pkt.md5` đủ 32 ký tự hex, gọi `Update.setMD5(pkt.md5)` để ESP32 tự đối chiếu checksum cuối phiên.
   - Kiểm tra `pkt.totalSize > 0` và gọi `Update.begin(pkt.totalSize)` để cấp phát phân vùng OTA trống trong Flash.
   - Thành công → bật `inProgress_ = true`, gửi ACK `"acknowledged"` (`"ota_begin_ok"`). Thất bại → gửi ACK `"failed"` kèm `Update.errorString()` (hoặc `"size_is_zero"`).

2. **Nhận và ghi từng mảnh firmware (`handleChunk`)**:
   - Kiểm tra lần lượt các điều kiện an toàn:
     - Phiên OTA đã mở chưa (`inProgress_`) → lỗi `"ota_not_started"`.
     - Độ dài dữ liệu hợp lệ (`0 < pkt.dataLen <= Protocol::OTA_MAX_CHUNK`) → gọi `abortWithError(..., "invalid_chunk_len")`.
     - Đúng thứ tự gói (`pkt.index == expectedIndex_`) → lỗi `"out_of_order"` (chỉ từ chối gói sai thứ tự, chưa abort để Gateway có thể xử lý/retry).
   - Ghi dữ liệu nhị phân vào Flash bằng **`Update.write(pkt.data, pkt.dataLen)`**. Nếu số byte ghi được khác `pkt.dataLen`, gọi `abortWithError(..., "chunk_<index>_write_fail")`.
   - Ghi thành công → tăng `expectedIndex_++` và gửi ACK `"acknowledged"` (`"chunk_<index>_ok"`).

3. **Kết thúc và xác nhận (`handleEnd`)**:
   - Kiểm tra `inProgress_` và đối chiếu đủ số chunk (`totalChunks_ > 0 && expectedIndex_ != totalChunks_` → abort với `"incomplete_chunks"`).
   - Đặt `inProgress_ = false` và gọi **`Update.end(true)`** để chốt phân vùng, kiểm tra MD5 và đánh dấu phân vùng mới làm boot partition.
   - Thành công → gửi ACK `"acknowledged"` (`"ota_end_ok"`), bật `restartPending_ = true` và lưu mốc `restartStartMs_ = millis()`. Thất bại → gửi ACK `"failed"` (`"ota_md5_or_end_failed"`).

4. **Trì hoãn rồi khởi động lại (`poll`)**:
   - Không gọi `ESP.restart()` ngay trong `handleEnd` mà chờ **`RESTART_DELAY_MS = 300 ms`** để gói ACK `"ota_end_ok"` kịp truyền qua ESP-NOW về Gateway trước khi chip reset sang firmware mới.

### Xử lý hủy lỗi (`abortWithError`)

- Khi gặp lỗi nghiêm trọng ở pha ghi chunk hoặc kết thúc thiếu gói, `abortWithError()` đặt `inProgress_ = false`, gọi `Update.abort()` để hủy bản ghi dở trong Flash (tránh làm hỏng firmware đang chạy hiện tại) và gửi ACK `"failed"` về Gateway.

---

**Tác giả:** Phan Quốc Huy
