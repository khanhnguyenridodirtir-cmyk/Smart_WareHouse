# Kiểm thử (Unit Test) trong PC_GateWay

Thư mục `tests/` chứa các bộ kiểm thử dùng thư viện chuẩn **`unittest`** của Python để kiểm tra tính đúng đắn của từng module trong `app/` trước khi tích hợp hoặc chạy thực tế với phần cứng ESP32 / CoreIoT.

---

## 1. Phân loại các file kiểm thử

### A. Bộ Unit Test tự động (`unittest.TestCase`)
Các file này chạy độc lập, không cần kết nối Serial hay mạng MQTT (dùng SQLite tạm `tempfile` và mock):

| File test | Module được kiểm thử | Nội dung kiểm tra chính |
| :--- | :--- | :--- |
| `test_unit_ai.py` | `app/ai/` (`feature_extractor`, `state_cache`, `predictor`, `controller`) | Công thức EMC/điểm sương, fallback lỗi DS18B20 (`-127°C`), tính `temp_rate`, nạp & suy luận `.pkl`, lỗi thiếu `.pkl`, `AIController` & Safety Guard quá nhiệt |
| `test_unit_processing.py` | `app/processing/` (`decoder`, `validator`, `normalizer`, `deduplicator`, `mapper`) | Giải mã JSON, kiểm tra schema bắt buộc, chuẩn hóa UTC, lọc trùng `sequence` & reset sau reboot, map sang model Pydantic |
| `test_unit_core.py` | `app/core/` (`dispatcher`, `pipeline`, `command_manager`, `health_monitor`) | Cô lập lỗi handler trong `Dispatcher`, luồng `Pipeline.process()`, gửi lệnh & xử lý ACK, phát hiện node offline |
| `test_unit_storage.py` | `app/storage/` (`database`, `telemetry_repository`, `command_repository`) | Khởi tạo bảng SQLite tạm, lưu/đọc telemetry mới nhất, lưu lệnh & cập nhật trạng thái từ `CommandAck` |
| `test_unit_dashboard_transform.py` | `app/dashboard/dashboard_transform.py` | Đăng ký/xóa zone, cập nhật telemetry grain & outdoor, cập nhật kết quả AI, chế độ `MANUAL`/`AUTO` |
| `test_coreiot_gateway.py` | `app/cloud/` (`core_iot_cuc`, `data_transform`, `command_rpc`), `app/dashboard/dashboard_command.py`, `app/ota/ota_manager.py` | Mapping payload CoreIoT, luồng RPC `mode.set` / `fan.set` / `ota.start`, đồng bộ Dashboard -> CoreIoT |
| `test_node_registry.py` | `app/storage/database.py`, `app/dashboard/dashboard_cuc.py` | Lưu bền vững danh sách node đăng ký & trạng thái `visible` trong SQLite |

### B. Các script kiểm thử thủ công / tích hợp (Manual Scripts)
Các file còn lại (`test_ai_pipeline.py`, `test_database.py`, `test_deduplicator.py`, `test_health_monitor.py`, `test_mapper.py`, `test_ota_virtual.py`, `test_processing.py`, `test_repository.py`, `test_coreiot_ping.py`, `test_gateway_push.py`) là các script chạy tay để thử nghiệm luồng thực tế hoặc kết nối MQTT trực tiếp. **Không chạy các file này bằng `unittest discover -p "test_*.py"`** vì một số script sẽ kết nối mạng hoặc ghi thẳng vào `data/granary.db`.

---

## 2. Cách chạy Unit Test

Mở terminal tại thư mục `src/PC_GateWay`:

```powershell
# Chạy toàn bộ các file test_unit_*.py mới
python -m unittest discover -s tests -p "test_unit_*.py" -v

# Chạy kèm các test tích hợp nội bộ (cloud & node registry)
python -m unittest tests/test_unit_ai.py tests/test_unit_processing.py tests/test_unit_core.py tests/test_unit_storage.py tests/test_unit_dashboard_transform.py tests/test_coreiot_gateway.py tests/test_node_registry.py -v
```

Chạy riêng một file hoặc một test case cụ thể:

```powershell
python -m unittest tests/test_unit_ai.py -v
python -m unittest tests.test_unit_ai.TestMoldPredictor.test_missing_models_raises_file_not_found -v
```

---

## 3. Nguyên tắc khi viết thêm Unit Test mới

1. **Kế thừa `unittest.TestCase`**: Đặt tên file theo mẫu `test_unit_<tên_module>.py` và hàm test bắt đầu bằng `test_`.
2. **Cô lập môi trường**:
   - Dùng `tempfile.TemporaryDirectory()` cho SQLite hoặc file model `.pkl` giả lập để không làm bẩn `data/granary.db`.
   - Dùng `unittest.mock.MagicMock` hoặc class giả lập (`DummySerial`) thay cho cổng Serial và MQTT thật.
3. **Kiểm tra cả trường hợp lỗi (Edge cases)**: Ngoài luồng chạy đúng, nên test thêm dữ liệu lỗi (JSON hỏng, thiếu file `.pkl`, gói tin trùng lặp, cảm biến lỗi `-127°C`).
