# Communication
BAUD_RATE = 115200
SERIAL_PORT = "COM3"
SERIAL_TIMEOUT = 1
MAX_LINE_SIZE = 1024

# System
DEVICE_NAME = "SMART_GRANARY"
DEBUG_MODE = True
PROTOCOL_VERSION  = 1 
# Storage
DATABASE_PATH = "data/granary.db"

# AI
AI_ENABLED = False



# ACK- Return config - cấu hình gửi lại khi không nhận được ACK
RETRY_COMMAND_CONFIG = {
    "enabled": True,          # Cờ bật/tắt tính năng tự động gửi lại khi quá hạn ACK
    "max_retries": 3,         # Số lần gửi lại tối đa trước khi bỏ cuộc hẳn
    "ttl_seconds": 5,        # Thời gian chờ ACK cho mỗi lần thử (giây)
}

# OTA
OTA_CONFIG = {
    "chunk_size":128,          # 60 bytes raw -> 120 chars Base64 -> tổng JSON < 245 bytes (chuẩn ESP-NOW)
    "ack_timeout_s": 5,        # Thời gian chờ ACK cho mỗi gói OTA
    "begin_timeout_s": 10,     # Thời gian chờ xóa Flash khi bắt đầu OTA
    "download_dir": "data/firmware",
}