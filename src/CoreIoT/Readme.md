# HƯỚNG DẪN CÔNG VIỆC – THÀNH VIÊN 3
## Phụ trách CoreIoT & Cloud – Smart Grain Warehouse

### 1. Mục tiêu công việc

Bạn phụ trách triển khai phần Cloud của hệ thống nhà kho lương thực thông minh trên nền tảng CoreIoT.

Nhiệm vụ chính là đưa dữ liệu từ PC Gateway lên CoreIoT, xây dựng giao diện giám sát, thiết lập các luật tự động hóa và cảnh báo khi điều kiện bảo quản lương thực có nguy cơ không an toàn.

Bạn không cần lập trình firmware ESP32 hoặc PC Gateway. Tuy nhiên, cần phối hợp với TV2 để thống nhất giao thức truyền dữ liệu và điều khiển RPC.

Các tiêu chí cần hướng đến:
- T11: Device Profile, Template, Dashboard.
- T12: RuleChain.
- T13: Notification.
- Hỗ trợ tích hợp T08 và T15 với TV2.

---

### 2. Công việc 1: Thiết lập thiết bị trên CoreIoT (T11)

**Mục tiêu:** Tạo hệ thống thiết bị trên CoreIoT để tiếp nhận và quản lý dữ liệu từ nhà kho.

Các bước thực hiện:

**Bước 1: Tạo Device Profile**

Tạo Profile dành cho các thiết bị trong hệ thống, có thể phân loại:
- Grain Node: Node cảm biến trong kho.
- Outdoor Node: Node cảm biến ngoài trời.
- PC Gateway: Thiết bị Gateway tổng hợp dữ liệu.

Nếu nền tảng hỗ trợ, có thể sử dụng các Profile riêng hoặc chung tùy theo khả năng quản lý thiết bị.

**Bước 2: Tạo các Device**

Tạo các thiết bị tương ứng trên CoreIoT:
- `grain-01`
- `outdoor-01`
- `pc-gateway-01`

Thiết lập Device Profile tương ứng và cấu hình thông tin kết nối cần thiết.

**Bước 3: Thống nhất Telemetry Key với TV2**

Các trường dữ liệu dự kiến nhận được:

| Telemetry Key | Ý nghĩa |
|---|---|
| air_temperature_c | Nhiệt độ không khí trong kho |
| grain_temperature_c | Nhiệt độ khối lương thực |
| air_humidity_pct | Độ ẩm trong kho |
| outdoor_temperature_c | Nhiệt độ ngoài trời |
| outdoor_humidity_pct | Độ ẩm ngoài trời |
| mold_risk | Mức nguy cơ nấm mốc từ AI |
| fan_status | Trạng thái quạt |
| node_status | Trạng thái node |

Lưu ý: Cần thống nhất với TV2 xem dữ liệu được gửi lên CoreIoT dưới dạng một Device tổng hợp hay nhiều Device riêng. Không tự ý đổi tên các trường dữ liệu sau khi hai bên đã thống nhất.

**Bước 4: Kiểm tra dữ liệu**

- Kiểm tra thiết bị có kết nối thành công không.
- Kiểm tra Telemetry có được cập nhật không.
- Kiểm tra thời gian cập nhật và giá trị cảm biến.
- Kiểm tra dữ liệu lịch sử có được lưu trữ không.

Kết quả cần bàn giao:
- Device Profile đã cấu hình.
- Các Device đã tạo.
- Ảnh chụp Telemetry thực tế trên CoreIoT.
- Danh sách Telemetry Key được thống nhất.

---

### 3. Công việc 2: Xây dựng Dashboard giám sát (T11)

**Mục tiêu:** Xây dựng giao diện giám sát tình trạng bảo quản lương thực trên kho từ xa.

Dashboard nên có các khu vực sau:

**Khu vực 1 – Môi trường trong kho**
- Nhiệt độ không khí.
- Độ ẩm không khí.
- Nhiệt độ khối lương thực.

**Khu vực 2 – Môi trường ngoài trời**
- Nhiệt độ bên ngoài.
- Độ ẩm bên ngoài.

**Khu vực 3 – Đánh giá nguy cơ**
- Mức nguy cơ nấm mốc từ AI.
- Trạng thái an toàn/cảnh báo/nguy hiểm.
- Thời điểm phát hiện nguy cơ gần nhất.

**Khu vực 4 – Điều khiển thiết bị**
- Nút bật quạt.
- Nút tắt quạt.
- Hiển thị trạng thái quạt.
- Hiển thị trạng thái kết nối của các node.

**Khu vực 5 – Lịch sử**
- Biểu đồ nhiệt độ theo thời gian.
- Biểu đồ độ ẩm theo thời gian.
- Lịch sử nguy cơ nấm mốc.
- Lịch sử sự kiện điều khiển quạt.

Không nhất thiết phải làm giao diện quá phức tạp. Ưu tiên Dashboard rõ ràng, dễ quan sát và có thể chứng minh được các chức năng trong video demo.

Kết quả cần bàn giao:
- Dashboard hoàn chỉnh.
- Ảnh chụp từng khu vực.
- Kiểm tra dữ liệu được cập nhật theo thời gian thực hoặc chu kỳ gửi dữ liệu.

---

### 4. Công việc 3: Xây dựng RuleChain (T12)

**Mục tiêu:** Sử dụng RuleChain trên CoreIoT để xử lý dữ liệu và thực hiện các hành động tự động.

Cần xây dựng ít nhất các luật sau:

**Luật 1 – Cảnh báo nhiệt độ lương thực cao**

- Nhận dữ liệu Telemetry.
- Kiểm tra `grain_temperature_c`.
- So sánh với ngưỡng nhiệt độ được nhóm lựa chọn.
- Nếu vượt ngưỡng, tạo sự kiện cảnh báo.

**Luật 2 – Cảnh báo độ ẩm cao**

- Kiểm tra `air_humidity_pct`.
- Nếu độ ẩm vượt ngưỡng trong kho, tạo cảnh báo.
- Có thể kết hợp với nhiệt độ để đánh giá điều kiện thuận lợi cho nấm mốc.

**Luật 3 – Cảnh báo nguy cơ nấm mốc từ AI**

- Nhận kết quả `mold_risk` do PC Gateway gửi lên.
- Kiểm tra mức nguy cơ.
- Nếu nguy cơ cao, tạo sự kiện cảnh báo.
- Ghi nhận thời điểm và mức độ nguy cơ.

Lưu ý quan trọng: Mô hình AI chạy tại PC Gateway do TV2 thực hiện. RuleChain chỉ tiếp nhận kết quả và xử lý tiếp trên CoreIoT, không cần xây dựng lại mô hình AI.

**Luật 4 – Phát hiện node mất kết nối**

- Theo dõi thời điểm nhận Telemetry gần nhất.
- Nếu quá thời gian quy định mà không nhận được dữ liệu, chuyển trạng thái node sang mất kết nối.
- Tạo sự kiện cảnh báo.

Cần thống nhất thời gian timeout với TV1 và TV2 dựa trên chu kỳ gửi dữ liệu thực tế.

Kết quả cần bàn giao:
- Các RuleChain đã hoạt động.
- Ảnh chụp sơ đồ xử lý.
- Mô tả điều kiện kích hoạt từng luật.
- Log hoặc kết quả thử nghiệm từng trường hợp.

---

### 5. Công việc 4: Thiết lập Notification (T13)

**Mục tiêu:** Gửi thông báo khi hệ thống phát hiện điều kiện bảo quản không an toàn.

Các trường hợp cần kiểm tra:

1. Nhiệt độ lương thực vượt ngưỡng.
2. Độ ẩm trong kho vượt ngưỡng.
3. AI phát hiện nguy cơ nấm mốc cao.
4. Node cảm biến mất kết nối.

Nội dung thông báo nên thể hiện:
- Tên thiết bị phát sinh cảnh báo.
- Loại cảnh báo.
- Giá trị cảm biến tại thời điểm phát hiện.
- Mức độ nghiêm trọng.
- Thời điểm phát sinh.

Cần cấu hình cơ chế Notification mà CoreIoT hỗ trợ và kiểm tra thông báo thực tế được gửi đến người dùng.

Không chỉ chụp ảnh cấu hình Notification. Cần có minh chứng thông báo đã được kích hoạt khi dữ liệu vượt ngưỡng.

Kết quả cần bàn giao:
- Notification đã cấu hình.
- Ảnh chụp thông báo thực tế.
- Kết quả kiểm tra các trường hợp cảnh báo.

---

### 6. Công việc 5: Phối hợp RPC với TV2 (T08, T15)

Đây là phần cần phối hợp chặt chẽ giữa TV2 và TV3.

**Phía TV3:**
- Cấu hình RPC trên CoreIoT.
- Tạo chức năng bật/tắt quạt trên Dashboard.
- Xác định method và tham số RPC.
- Kiểm tra lệnh được gửi từ CoreIoT đến PC Gateway.
- Kiểm tra trạng thái phản hồi từ Gateway.

**Phía TV2:**
- Xây dựng class nhận và giải mã RPC.
- Xử lý lệnh điều khiển.
- Chuyển lệnh thành packet ESP-NOW.
- Gửi đến Grain Node.
- Nhận ACK và phản hồi trạng thái thiết bị.

Ví dụ giao thức thống nhất:

`fan.set`

Tham số:
- `enabled`: true/false.
- `duration_s`: thời gian chạy quạt.

Quy trình cần kiểm thử:

Dashboard CoreIoT → RPC → PC Gateway → ESP32 Gateway → ESP-NOW → Grain Node → Quạt.

Sau khi thực thi, trạng thái quạt cần được cập nhật ngược lên CoreIoT.

Không được chỉ kiểm tra nút bấm trên Dashboard. Phải kiểm tra lệnh thực sự đến được thiết bị và có phản hồi.

---

### 7. Công việc 6: Lưu cấu hình và bàn giao GitHub

Tạo nhánh:

`feature/coreiot-cloud`

Trong repository, lưu trữ các cấu hình đã triển khai:

```text
coreiot/
├── exports/
│   ├── device_profiles/
│   ├── dashboards/
│   └── rulechains/
├── screenshots/
│   ├── dashboard/
│   ├── rulechain/
│   └── notifications/
└── README.md
```

Các file JSON là cấu hình được Export từ CoreIoT nếu nền tảng hỗ trợ. Không cần tự viết JSON thay cho việc cấu hình trực tiếp trên nền tảng.

README cần ghi:
- Các thiết bị đã tạo.
- Các Telemetry Key sử dụng.
- Các Dashboard đã xây dựng.
- Các RuleChain và điều kiện kích hoạt.
- Cách cấu hình Notification.
- Cách cấu hình RPC.
- Hướng dẫn import lại cấu hình nếu có hỗ trợ.

Không commit Access Token, mật khẩu hoặc thông tin xác thực thật lên GitHub.

---

### 8. Danh sách kiểm tra trước khi hoàn thành

- [ ] Tạo Device Profile và các Device.
- [ ] Nhận được Telemetry từ PC Gateway.
- [ ] Dashboard hiển thị đầy đủ dữ liệu.
- [ ] Có biểu đồ lịch sử nhiệt độ và độ ẩm.
- [ ] Hiển thị được kết quả AI.
- [ ] Xây dựng RuleChain cảnh báo nhiệt độ.
- [ ] Xây dựng RuleChain cảnh báo độ ẩm.
- [ ] Xây dựng RuleChain tiếp nhận nguy cơ nấm mốc từ AI.
- [ ] Có cơ chế phát hiện node mất kết nối.
- [ ] Notification hoạt động thực tế.
- [ ] RPC bật/tắt quạt hoạt động từ Dashboard.
- [ ] Nhận được trạng thái phản hồi từ thiết bị.
- [ ] Lưu cấu hình và minh chứng lên GitHub.

### 9. Minh chứng cần chuẩn bị cho báo cáo

| Tiêu chí | Minh chứng |
|---|---|
| T11 | Ảnh Device Profile, Device, Dashboard, biểu đồ Telemetry |
| T12 | Sơ đồ RuleChain và log các luật được kích hoạt |
| T13 | Ảnh Notification thực tế |
| T08 | Minh chứng luồng PC Gateway gửi/nhận dữ liệu với CoreIoT (phối hợp TV2) |
| T15 | Minh chứng đồng bộ và trao đổi giữa Gateway local với CoreIoT (phối hợp TV2) |

**Ưu tiên thực hiện:** Hoàn thành T11 trước để có nơi tiếp nhận và hiển thị dữ liệu. Tiếp theo làm T12, T13. Cuối cùng tích hợp RPC và kiểm thử toàn bộ hệ thống với TV2.

Lưu ý: Chỉ đánh dấu hoàn thành tiêu chí khi đã có chức năng chạy thực tế và minh chứng tương ứng.