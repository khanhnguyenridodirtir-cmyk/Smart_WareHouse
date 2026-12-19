# Smart Warehouse — Hướng dẫn Sử dụng & Đo đạc Thực nghiệm

Nhánh này dùng để vận hành hệ thống **Smart Warehouse**, chạy kiểm thử đơn vị (`unittest`), đánh giá mô hình Edge AI và đo đạc số liệu thực nghiệm phục vụ báo cáo thông qua công cụ lọc log `scripts/test_runner.py` (giữ nguyên luồng chạy chính của `app/main.py`).

---

## 1. Hướng dẫn cài đặt & chạy nhanh

### A. Nạp firmware cho các node ESP32 (PlatformIO)
```powershell
pio run -e grain_node -t upload
pio run -e outdoor_node -t upload
pio run -e gateway -t upload
```

### B. Chuẩn bị môi trường PC Gateway
1. Tạo file `src/PC_GateWay/.env` với `COREIOT_ACCESS_TOKEN` và `SERIAL_PORT` (ví dụ `COM3`).
2. Cài đặt thư viện & vào thư mục `src/PC_GateWay`:
   ```powershell
   cd src\PC_GateWay
   pip install -r requirements.txt
   ```
3. (Nếu chưa có file `.pkl`) Train và đánh giá mô hình Edge AI:
   ```powershell
   python -m scripts.train_ai_model
   python -m scripts.evaluate_ai_model
   ```

### C. Chạy hệ thống ở chế độ vận hành bình thường
```powershell
python -m app.main
```
- Mở Local Web Dashboard tại: `http://127.0.0.1:8000`
- Các lệnh nhanh trong terminal khi đang chạy: `ota`, `sim on`, `sim off`.

---

## 2. Công cụ Đo đạc & Lọc Log (`scripts/test_runner.py`)

Khi cần đo số liệu cho báo cáo, chạy `scripts/test_runner.py` **thay cho** `python -m app.main` để chỉ hiển thị log của đúng thành phần cần đo, tự tính bảng tóm tắt và lưu lại log thô.

### Các cờ cấu hình
| Cờ | Ý nghĩa | Ví dụ |
| :--- | :--- | :--- |
| `--mode <tên>` | Chế độ đo & lọc log (`rf`, `cmd`, `ota`, `ai`, `health`) — **bắt buộc** | `--mode rf` |
| `--duration <giây>` | Tự động dừng sau N giây (bỏ qua = chạy tới khi bấm `Ctrl + C`) | `--duration 60` |
| `--node <node_id>` | Chỉ thống kê & hiển thị cho 1 node cụ thể | `--node grain-01` |
| `--dry-run` | Chạy giả lập không cần phần cứng (riêng `--mode ai --dry-run` chạy đủ 5 kịch bản qua `AIController` & `.pkl` thật) | `--mode ai --dry-run` |

### File kết quả tự động lưu
Mỗi lần chạy xong, hệ thống tự lưu 2 file trong `src/PC_GateWay/logs/`:
- `raw_<mode>_<timestamp>.log`: Toàn bộ log thô chưa lọc để đối chiếu.
- `summary_<mode>_<timestamp>.txt`: Bảng tóm tắt số liệu cuối phiên.

---

## 3. Các phần cần đo đạc thực nghiệm

### Test 1 — Truyền thông ESP-NOW & Tỷ lệ mất gói theo khoảng cách (`--mode rf`)
- **Mục tiêu:** Đo số gói nhận được, số `sequence` bị nhảy/mất, gói trùng lặp và tỷ lệ nhận thành công (**PDR %**) ở nhiều mốc khoảng cách (ví dụ: `5m`, `13m`, `21m` xuyên tường, `28m`, `30m+`).
- **Lệnh chạy (tại mỗi mốc khoảng cách, đo cố định 60s):**
  ```powershell
  python scripts/test_runner.py --mode rf --duration 60 --node grain-01
  ```
- **Lưu ý:** Giữ nguyên vị trí node trong suốt 60s; giữ lại đoạn log chứng minh lọc trùng `sequence` nếu có.

### Test 2 — Mất Internet & Lưu đệm biên SQLite (`granary.db`) (`--mode health`)
- **Mục tiêu:** Chứng minh khi mất Internet, Edge AI + Local Dashboard vẫn điều khiển quạt bình thường, toàn bộ telemetry được lưu đệm `100%` vào SQLite, tự `reconnect` MQTT khi có mạng lại, và `HealthMonitor` phát hiện được node `OFFLINE`/`ONLINE` (`offline_timeout_s = 15s`).
- **Cách thực hiện:**
  1. Chạy theo dõi trạng thái kết nối:
     ```powershell
     python scripts/test_runner.py --mode health
     ```
  2. Ngắt Wi-Fi/mạng trên PC tối thiểu **1–5 phút** (để vượt `keepalive=60s` và kích hoạt mất kết nối MQTT), lặp lại 3 lần; kiểm tra quạt vẫn chạy trên Local Dashboard.
  3. Bật lại mạng, `test_runner` tự đo thời gian `CloudCoreIoT` tự `reconnect` và số gói đã lưu đệm SQLite lúc offline trong `summary_health_*.txt`.
  4. (Tùy chọn) Rút nguồn `grain-01` > 15s rồi cắm lại để ghi nhận chuyển trạng thái `OFFLINE <-> ONLINE` của `HealthMonitor`, và đối chiếu thêm bảng `telemetry` qua:
     ```powershell
     python tests/readDB.py
     ```

### Test 3 — Đánh giá Edge AI, 5 tình huống quyết định quạt & Unit Test (`--mode ai`)
- **Đánh giá mô hình trên tập kiểm thử 1.600 mẫu (`Accuracy`, `MAE`, `R²`, `Precision/Recall/F1`, `Confusion Matrix`):**
  ```powershell
  python -m scripts.evaluate_ai_model
  ```
- **Chạy tự động 5 tình huống quyết định quạt** (`SAFE`, `DANGER` + ngoài trời khô, khóa ẩm khi ngoài trời ẩm hơn, xả nhiệt khẩn cấp `>= 40°C`, chế độ `MANUAL` nhường quyền):
  ```powershell
  python scripts/test_runner.py --mode ai --dry-run
  ```
  *(Hoặc dùng `python scripts/test_runner.py --mode ai --node grain-01` nếu muốn thu log trực tiếp từ phần cứng thật.)*

### Test 4 — Độ trễ 2 chiều & Cảnh báo Notification (`--mode cmd`)
- **Độ trễ lệnh điều khiển → `ACK` (`N = 20` lần từ CoreIoT Dashboard và/hoặc Local Dashboard, mục tiêu `< 1500 ms`):**
  ```powershell
  python scripts/test_runner.py --mode cmd --node grain-01
  ```
  *(Bấm bật/tắt quạt 20 lần rồi nhấn `Ctrl + C` để lấy `RTT min / avg / max (ms)` và tỷ lệ `ACK` thành công. Lưu ý: nếu retry theo `ttl_seconds = 5s`, RTT sẽ cộng thêm chu kỳ chờ 5s/lần; lệnh timeout cả 4 lần sau 20s không tính vào RTT.)*
- **Độ trễ Cảm biến → CoreIoT Dashboard (`N = 30` gói, mục tiêu `< 2000 ms`):** Đối chiếu timestamp giữa lúc `PC_GateWay` nhận từ Serial/đẩy MQTT trong `logs/raw_*.log` và timestamp trên CoreIoT.
- **RuleChain & Notification:** Gõ `sim on` trong terminal để ép vượt ngưỡng `DANGER` và chụp ảnh Notification trên CoreIoT.

### Test 5 — Cập nhật Firmware OTA đa chặng (`--mode ota`)
- **Mục tiêu:** Nạp file `.bin` qua chuỗi `CoreIoT → PC_GateWay → EspNow_node → grain-01` (**3 lần**, mục tiêu `< 120 s`).
- **Lệnh chạy:**
  ```powershell
  python scripts/test_runner.py --mode ota
  ```
- Kích hoạt nạp OTA từ CoreIoT / Local Dashboard (hoặc gõ `ota`), ghi nhận tổng thời gian (`s`), kích thước / số chunk, tốc độ (`bytes/s`) và log version firmware trước/sau khi nạp.

---

## 4. Chạy kiểm thử tự động (`unittest`)

Chạy toàn bộ 34 unit test cases của `PC_GateWay` (cô lập bằng SQLite tạm và mock, không cần phần cứng):

```powershell
cd src\PC_GateWay
python -m unittest tests/test_unit_ai.py tests/test_unit_processing.py tests/test_unit_core.py tests/test_unit_storage.py tests/test_unit_dashboard_transform.py tests/test_unit_test_runner.py tests/test_coreiot_gateway.py tests/test_node_registry.py -v
```
Chi tiết từng file test xem thêm tại [src/PC_GateWay/tests/README.md](src/PC_GateWay/tests/README.md).
