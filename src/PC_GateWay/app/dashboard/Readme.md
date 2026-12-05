# MODULE LOCAL DASHBOARD — SMART GRANARY GATEWAY (`app/dashboard`)

> **TRẠNG THÁI TIẾN ĐỘ:** `[GIAI ĐOẠN 4/4 - ĐÃ HOÀN THÀNH]` Hoàn thiện toàn bộ kiến trúc module, tầng Backend (FastAPI + WebSocket), giao diện vận hành cục bộ (SCADA Light + Tab đa kho động), đấu nối `app/main.py` và kiểm thử toàn luồng nghiệp vụ.

---

## 1. Tuyên thệ nguyên tắc thiết kế (Architectural Commitments)

Với vai trò là tầng giao diện vận hành cục bộ tại nhà kho, module `app/dashboard` tuân thủ tuyệt đối 5 nguyên tắc cốt lõi của hệ thống `PC_GateWay`:

1. **Không xâm lấn lõi nghiệp vụ (Zero Core Pollution):** Giao diện chỉ đóng vai trò là một Adapter ngoại vi gắn vào `Dispatcher`. Tuyệt đối không viết logic tính toán AI, logic retry gói tin hay truy vấn trực tiếp cổng Serial bên trong các route HTTP/WebSocket.
2. **Tôn trọng trọng tài phân quyền (`DataflowTraffic`):** Mọi thao tác bật/tắt quạt từ Local Dashboard đều phải đăng ký giữ quyền ưu tiên qua `DataflowTraffic.request_manual_override()` giống hệt lệnh từ CoreIoT Cloud, đảm bảo AI không tự động bật/tắt đè lên thao tác của thủ kho.
3. **Đồng nhất quy chuẩn đặt tên:** Sử dụng `PascalCase` cho tên lớp (`Dashboard_CUC`, `DashboardServer`, `DashboardTransform`, `DashboardCommand`) và `snake_case` cho tên file, tên hàm, biến cấu hình — phản chiếu đúng cấu trúc đã chuẩn hóa ở `app/cloud/`.
4. **Thiết kế hướng vận hành thực tế tại nhà kho:** Kết hợp dải thẻ chọn kho nhanh (tự động sinh thẻ mới khi phát hiện node `grain-*` mới) dùng chung 1 trạm thời tiết ngoài trời (`outdoor-01`), chữ số lớn tương phản cao dễ đọc từ xa, hiển thị trạng thái vòng kín (chỉ báo quạt BẬT khi nhận phản hồi từ phần cứng).
5. **Gọn nhẹ & Dễ mở rộng:** Chạy ngầm chung tiến trình với `app/main.py` qua `FastAPI + Uvicorn + WebSocket` kết hợp `HTML/CSS/JS thuần`, không cài đặt Node.js hay `node_modules` nặng nề.

---

## 2. Lộ trình triển khai

- [x] **Giai đoạn 1:** Chốt kiến trúc 4 lớp, quy chuẩn đặt tên và phác thảo bố cục giao diện (Tab đa kho Mẫu 3 + Tông màu SCADA sáng Mẫu 1).
- [x] **Giai đoạn 2:** Xây dựng tầng Backend (`dashboard_transform.py`, `dashboard_command.py`, `dashboard_server.py`, `dashboard_cuc.py`).
- [x] **Giai đoạn 3:** Hiện thực giao diện Web (`index.html`, `styles.css`, `app.js`) hỗ trợ tự động sinh thẻ kho `grain-*`, biểu đồ xu hướng, điều khiển quạt có đếm ngược khóa AI và trạm nạp OTA `.bin`.
- [x] **Giai đoạn 4:** Đấu nối vào `app/main.py`, tách chế độ `DEBUG_MODE` / vận hành thật, bổ sung lớp bảo vệ quá nhiệt cho AI và kiểm thử toàn luồng.

---

## 3. Cấu trúc thư mục & Chức năng từng thành phần

```text
src/PC_GateWay/app/dashboard/
├── README.md                    # Tài liệu kiến trúc, quy ước và hướng dẫn vận hành module
├── __init__.py                  # Export các lớp giao tiếp chính của module
├── dashboard_cuc.py             # Bộ điều phối trung tâm gắn vào Dispatcher của PC Gateway
├── dashboard_server.py          # FastAPI + Uvicorn + WebSocket Server chạy luồng nền
├── dashboard_transform.py       # Chuẩn hóa Telemetry, AIResult, trạng thái OTA và lịch sử biểu đồ
├── dashboard_command.py         # Định tuyến lệnh từ Web xuống DataflowTraffic / CommandManager / OTAManager / AIController
└── static/
    ├── index.html               # Giao diện vận hành nhà kho (SCADA Light + Multi-zone Tabs)
    ├── styles.css               # Hệ thống giao diện tương phản cao, tự thích ứng kích thước màn hình
    └── app.js                   # Quản lý WebSocket realtime, biểu đồ Chart.js và tương tác điều khiển