# Smart Warehouse — Hướng dẫn Chạy PC_GateWay bằng Docker

Nhánh này đóng gói **PC_GateWay** (Pipeline, SQLite, Edge AI, Local Web Dashboard, CoreIoT Cloud, OTA Manager) vào **Docker** để bất kỳ máy nào có Docker Desktop / Docker Engine đều có thể chạy ngay mà không cần cài đặt môi trường Python thủ công.

---

## 1. Chuẩn bị trước khi chạy

1. Cài đặt **Docker Desktop** (Windows/macOS) hoặc **Docker Engine + Docker Compose** (Linux).
2. Đi tới thư mục `src/PC_GateWay` và tạo file `.env` từ file mẫu:
   ```powershell
   cd src\PC_GateWay
   copy .env.example .env
   ```
3. Mở `.env` và điền `COREIOT_ACCESS_TOKEN` (lấy Access Token của Gateway Device trên `app.coreiot.io`, hoặc **để trống** nếu chỉ chạy Local Web Dashboard offline).

---

## 2. Cách chạy trên Windows (Không cần `usbipd` hay quyền Admin)

Do Docker Desktop trên Windows chạy trong WSL2 nên không đọc trực tiếp cổng `COMx`. Hệ thống sử dụng cầu nối nhẹ `scripts/serial_tcp_bridge.py` chạy bằng user thường:

1. **Terminal 1 — Cài `pyserial` (chỉ cần 1 lần) và mở cầu nối Serial trên Windows** *(bỏ qua bước này nếu chưa cắm mạch ESP32 Gateway)*:
   ```powershell
   cd src\PC_GateWay
   pip install pyserial
   python scripts/serial_tcp_bridge.py
   ```
   *(Hoặc chỉ định rõ cổng COM: `python scripts/serial_tcp_bridge.py --port COM3`)*

2. **Terminal 2 — Build & Khởi chạy Docker:**
   ```powershell
   cd src\PC_GateWay
   docker compose up --build
   ```

3. Mở trình duyệt truy cập **Local Web Dashboard** tại:
   `http://localhost:8000`

---

## 3. Cách chạy trên Linux / Raspberry Pi (Cắm USB trực tiếp)

1. Trong `src/PC_GateWay/.env`, thêm dòng sau để Docker dùng cổng USB trực tiếp:
   ```env
   DOCKER_SERIAL_PORT=auto
   ```
2. Trong `src/PC_GateWay/docker-compose.yml`, bỏ chú thích hoặc thêm mục `devices` dưới service `pc_gateway`:
   ```yaml
   devices:
     - /dev/ttyUSB0:/dev/ttyUSB0
   ```
3. Khởi chạy:
   ```bash
   cd src/PC_GateWay
   docker compose up --build -d
   ```

---

## 4. Chế độ chạy thử không cần phần cứng

Nếu người dùng khác chỉ muốn chạy thử **Web Dashboard**, **SQLite** và **Edge AI** mà chưa có mạch ESP32:
```powershell
cd src\PC_GateWay
docker compose up --build
```
Container tự động nạp/train sẵn 2 model AI (`mold_classifier.pkl`, `ssl_regressor.pkl`) và mở giao diện Web tại `http://localhost:8000`.

---

## 5. Các lệnh Docker thường dùng

```powershell
# Chạy ngầm (background)
docker compose up -d --build

# Xem log realtime của Gateway
docker compose logs -f pc_gateway

# Dừng và gỡ container (dữ liệu SQLite trong ./data và log trong ./logs vẫn được giữ lại)
docker compose down
```
