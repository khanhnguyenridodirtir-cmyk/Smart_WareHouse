# PC Gateway – Smart Grain Warehouse

## 1. Giới thiệu

PC Gateway là thành phần xử lý tại biên (Edge Gateway) của hệ thống Smart Grain Warehouse. Đây là lớp trung gian kết nối giữa ESP32 Gateway và Core IoT, chịu trách nhiệm tiếp nhận, xử lý, phân tích và đồng bộ dữ liệu từ các thiết bị cảm biến trong kho.

Khác với ESP32 Gateway, vốn đảm nhiệm việc quản lý kết nối ESP-NOW và giao tiếp với các node cảm biến, PC Gateway tập trung vào xử lý dữ liệu ở mức ứng dụng. Hệ thống được xây dựng bằng Python, cho phép mở rộng các chức năng phân tích dữ liệu, phát hiện rủi ro và điều khiển thiết bị tại chỗ.

Các chức năng chính:

- **Data Acquisition:** Tiếp nhận telemetry dạng JSON từ ESP32 Gateway thông qua USB/Serial.
- **Data Processing:** Kiểm tra tính hợp lệ, chuẩn hóa và loại bỏ dữ liệu trùng lặp hoặc không còn phù hợp.
- **Edge Intelligence:** Phân tích dữ liệu tại chỗ bằng Rule Engine hoặc Edge AI nhằm phát hiện các nguy cơ ảnh hưởng đến chất lượng và an toàn của lương thực.
- **Local Storage:** Lưu trữ dữ liệu và hàng đợi đồng bộ bằng SQLite, đảm bảo dữ liệu không bị mất khi kết nối Internet gián đoạn.
- **Cloud Synchronization:** Đồng bộ telemetry, cảnh báo và trạng thái thiết bị lên Core IoT.
- **Device Control:** Tiếp nhận và định tuyến lệnh điều khiển từ Core IoT hoặc quyết định cục bộ xuống ESP32 Gateway.

### 1.1. Nguyên tắc thiết kế

Hệ thống được xây dựng dựa trên các nguyên tắc sau:

1. **Separation of Responsibilities:** Mỗi module chỉ đảm nhiệm một nhóm chức năng cụ thể, hạn chế phụ thuộc trực tiếp giữa các thành phần.
2. **Edge-first Processing:** Các chức năng phát hiện rủi ro quan trọng phải hoạt động được ngay cả khi mất kết nối Internet.
3. **Data Reliability:** Telemetry hợp lệ phải được lưu vào bộ nhớ cục bộ trước khi thực hiện đồng bộ lên Cloud.
4. **Traceable Control:** Mỗi quyết định điều khiển cần lưu lại nguồn quyết định, lý do, thời điểm và trạng thái phản hồi ACK.
5. **Single Serial Ownership:** Chỉ một thành phần được phép quản lý và mở kết nối Serial đến ESP32 Gateway tại một thời điểm.

---

## 2. Kiến trúc thư mục

Cấu trúc thư mục được tổ chức theo chức năng, giúp phân chia trách nhiệm giữa các module và thuận tiện cho việc mở rộng hệ thống.

```text
PC_GateWay/
│
├── app/
│   │
│   ├── main.py
│   │
│   ├── communication/
│   │   ├── __init__.py
│   │   └── serial_client.py
│   │
│   ├── config/
│   │   ├── __init__.py
│   │   └── setting.py
│   │
│   ├── core/
│   │   ├── __init__.py
│   │   ├── pipeline.py
│   │   ├── dispatcher.py
│   │   └── hooks.py
│   │
│   ├── models/
│   │   ├── __init__.py
│   │   ├── base.py
│   │   ├── telemetry.py
│   │   ├── command.py
│   │   ├── response.py
│   │   └── ai_result.py
│   │
│   ├── processing/
│   │   ├── __init__.py
│   │   ├── decoder.py
│   │   ├── validator.py
│   │   ├── normalizer.py
│   │   └── deduplicator.py
│   │
│   ├── storage/
│   │   ├── __init__.py
│   │   ├── database.py
│   │   └── telemetry_repository.py
│   │
│   ├── ai/
│   │   ├── __init__.py
│   │   ├── rule_engine.py
│   │   └── risk_analyzer.py
│   │
│   └── cloud/
│       ├── __init__.py
│       └── cloud_client.py
│
├── data/
│
├── tests/
│
├── .env
├── .gitignore
├── requirements.txt
└── README.md
```

### 2.1. Mô tả các thành phần

| Thành phần | Chức năng |
|---|---|
| `main.py` | Điểm khởi chạy ứng dụng, khởi tạo và quản lý vòng đời Gateway. |
| `communication/` | Quản lý giao tiếp với phần cứng và các giao thức truyền thông. |
| `config/` | Lưu trữ cấu hình hệ thống như Serial, Database và AI. |
| `core/` | Điều phối hoạt động, quản lý pipeline, dispatcher và hooks. |
| `models/` | Định nghĩa các cấu trúc dữ liệu dùng chung trong hệ thống. |
| `processing/` | Giải mã, xác thực, chuẩn hóa và xử lý dữ liệu đầu vào. |
| `storage/` | Quản lý SQLite, lịch sử dữ liệu và hàng đợi đồng bộ. |
| `ai/` | Phân tích dữ liệu, xây dựng Rule Engine và đánh giá rủi ro. |
| `cloud/` | Quản lý kết nối và đồng bộ dữ liệu với Core IoT. |
| `data/` | Lưu trữ Database và dữ liệu runtime tại máy Gateway. |
| `tests/` | Chứa các chương trình kiểm thử cho từng module và toàn hệ thống. |

### 2.2. Trách nhiệm chi tiết của các module

**Communication**

- `serial_client.py`: Quản lý kết nối Serial với ESP32 Gateway, đọc và gửi dữ liệu theo giao thức JSON Lines.
- Chỉ module này được trực tiếp sở hữu kết nối Serial.

**Config**

- `setting.py`: Quản lý các thông số cấu hình như cổng Serial, baud rate, đường dẫn Database và trạng thái bật/tắt AI.

**Core**

- `pipeline.py`: Kết nối các thành phần thành luồng xử lý thống nhất.
- `dispatcher.py`: Phân phối sự kiện đến các thành phần đã đăng ký.
- `hooks.py`: Cung cấp cơ chế đăng ký callback để các module có thể mở rộng chức năng mà không cần sửa trực tiếp pipeline.

**Models**

- `base.py`: Định nghĩa các thành phần dữ liệu cơ sở và cấu hình dùng chung.
- `telemetry.py`: Định nghĩa dữ liệu cảm biến nhận từ các node.
- `command.py`: Định nghĩa cấu trúc lệnh điều khiển.
- `response.py`: Định nghĩa phản hồi và trạng thái ACK.
- `ai_result.py`: Định nghĩa kết quả phân tích và đánh giá rủi ro.

**Processing**

- `decoder.py`: Chuyển đổi dữ liệu JSON thành các đối tượng Model.
- `validator.py`: Kiểm tra schema, version, type và tính hợp lệ của dữ liệu.
- `normalizer.py`: Chuẩn hóa đơn vị đo và bổ sung thông tin thời gian tiếp nhận.
- `deduplicator.py`: Phát hiện và loại bỏ các gói dữ liệu trùng lặp hoặc quá cũ.
- `mapper.py` : Ánh xạ dữ liệu đầu vào thành object với kiểu được thiết lập trong models.

**Storage**

- `database.py`: Quản lý kết nối, khởi tạo và thao tác với SQLite.
- `telemetry_repository.py`: Cung cấp giao diện lưu trữ và truy xuất telemetry, cảnh báo và hàng đợi đồng bộ.

**AI**

- `rule_engine.py`: Thực thi các luật đánh giá dựa trên ngưỡng và điều kiện được cấu hình.
- `risk_analyzer.py`: Tổng hợp dữ liệu và đánh giá mức độ rủi ro của môi trường bảo quản.

**Cloud**

- `cloud_client.py`: Quản lý giao tiếp với Core IoT thông qua MQTT hoặc HTTPS, bao gồm đồng bộ dữ liệu và tiếp nhận lệnh.

---

## 3. Quy ước lập trình

Để đảm bảo mã nguồn nhất quán và dễ bảo trì, toàn bộ dự án sử dụng các quy ước sau.

### 3.1. Quy ước đặt tên

Tuân theo phong cách PEP 8 của Python.

| Đối tượng | Quy ước | Ví dụ |
|---|---|---|
| Tên thư mục | `snake_case` | `communication/` |
| Tên file | `snake_case.py` | `serial_client.py` |
| Class | `PascalCase` | `GrainTelemetry` |
| Function | `snake_case` | `validate_telemetry()` |
| Variable | `snake_case` | `device_id` |
| Constant | `UPPER_SNAKE_CASE` | `MAX_LINE_SIZE` |
| Private method/attribute | Bắt đầu bằng `_` | `_parse_message()` |

Không sử dụng chữ hoa tùy tiện trong tên file hoặc tên thư mục.

### 3.2. Quy ước thiết kế module

Mỗi module cần tuân thủ các nguyên tắc:

1. **Single Responsibility:** Một module chỉ nên đảm nhiệm một nhóm chức năng có liên quan.
2. **Loose Coupling:** Hạn chế phụ thuộc trực tiếp vào implementation của module khác.
3. **High Cohesion:** Các thành phần trong cùng module phải có chức năng liên quan chặt chẽ.
4. **Explicit Dependencies:** Các thành phần cần thiết nên được truyền vào thông qua constructor hoặc tham số thay vì truy cập trực tiếp biến toàn cục.
5. **Interface Consistency:** Các module giao tiếp thông qua Model hoặc interface đã thống nhất.

Không thực hiện các thao tác thuộc module khác một cách trực tiếp. Ví dụ, `decoder.py` không được tự ghi Database hoặc gửi lệnh Serial.

### 3.3. Quy ước dữ liệu

- Các cấu trúc dữ liệu trao đổi giữa các module phải được định nghĩa trong `models/`.
- Sử dụng Pydantic để kiểm tra và xác thực dữ liệu đầu vào.
- Phân biệt rõ dữ liệu thô nhận từ thiết bị và dữ liệu đã được chuẩn hóa.
- Thời gian lưu trữ sử dụng UTC và định dạng ISO 8601.
- Các đơn vị đo phải được thống nhất, ví dụ nhiệt độ sử dụng °C và độ ẩm sử dụng %.
- Các bản tin phải có `type` và `version` để hỗ trợ kiểm soát phiên bản giao thức.

### 3.4. Quy ước xử lý lỗi

- Không sử dụng `except:` trống để bỏ qua mọi lỗi.
- Chỉ bắt các exception có thể xử lý tại module hiện tại.
- Lỗi dữ liệu đầu vào không được làm dừng toàn bộ pipeline.
- Lỗi kết nối cần được ghi log và xử lý bằng cơ chế reconnect có kiểm soát.
- Không che giấu lỗi bằng cách trả về dữ liệu mặc định không hợp lệ.

### 3.5. Quy ước Logging

Sử dụng module `logging` có sẵn của Python thay vì sử dụng `print()` trong mã nguồn chính thức. Ngoài ra còn hổ trợ chế độ DEBUG thông qua cờ DEBUG_MODE ở setting nếu không muốn hiện log quá nhiều chỉ muốn để các log quan trọng thì có thể tắt cờ DEBUG_MODE.

Các mức logging:

| Level | Mục đích |
|---|---|
| `DEBUG` | Thông tin phục vụ kiểm tra và phát triển. |
| `INFO` | Thông tin hoạt động bình thường của hệ thống. |
| `WARNING` | Sự kiện bất thường nhưng hệ thống vẫn tiếp tục hoạt động. |
| `ERROR` | Lỗi xử lý hoặc lỗi giao tiếp cần được ghi nhận. |
| `CRITICAL` | Lỗi nghiêm trọng ảnh hưởng đến khả năng hoạt động của hệ thống. |

### 3.6. Quy ước kiểm thử

- Mỗi module quan trọng cần có unit test tương ứng.
- Kiểm thử cả trường hợp dữ liệu hợp lệ và không hợp lệ.
- Sử dụng dữ liệu giả lập để kiểm thử Serial, Database và Cloud khi không có phần cứng thực tế.
- Các chức năng liên quan đến điều khiển phải kiểm tra cả trường hợp ACK thành công, thất bại và timeout.
- Không phụ thuộc vào thiết bị thật trong các unit test thông thường.

---

## 4. Nguyên tắc mở rộng và phát triển

Trong quá trình phát triển, cần tuân thủ một số nguyên tắc:

- Không đưa logic xử lý nghiệp vụ vào `main.py`.
- Không để AI phụ thuộc trực tiếp vào Serial hoặc Cloud.
- Không để Cloud Client tự ý thay đổi dữ liệu gốc trong Database.
- Không gửi telemetry lên Cloud trước khi lưu thành công vào hàng đợi cục bộ.
- Không phát lệnh điều khiển nếu chưa hoàn tất bước xác thực lệnh.
- Các quyết định điều khiển phải có thông tin truy vết và cơ chế xác nhận ACK.
- Mỗi chức năng mới cần được đặt vào module có trách nhiệm tương ứng, tránh tập trung quá nhiều logic vào một file.

**Lưu ý:** Cấu trúc thư mục trên là kiến trúc mục tiêu của PC Gateway. Các file chưa được triển khai sẽ được bổ sung theo từng giai đoạn, không yêu cầu tạo sẵn toàn bộ implementation ngay từ đầu.