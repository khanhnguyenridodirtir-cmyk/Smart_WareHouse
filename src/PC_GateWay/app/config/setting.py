import os
from pathlib import Path
from dotenv import load_dotenv
BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / ".env")

# Communication
#1 Cấu hình CoreIoT
COREIOT_HOST: str = os.getenv("COREIOT_HOST", "app.coreiot.io")
COREIOT_PORT: int = int(os.getenv("COREIOT_PORT", "1883"))
COREIOT_ACCESS_TOKEN: str = os.getenv("COREIOT_ACCESS_TOKEN", "")
GATEWAY_CONNECT_TOPIC: str = os.getenv("GATEWAY_CONNECT_TOPIC", "v1/gateway/connect")
GATEWAY_DISCONNECT_TOPIC: str = os.getenv("GATEWAY_DISCONNECT_TOPIC", "v1/gateway/disconnect")
GATEWAY_ATTRIBUTES_TOPIC: str = os.getenv("GATEWAY_ATTRIBUTES_TOPIC", "v1/gateway/attributes")
TELEMETRY_TOPIC: str = os.getenv("TELEMETRY_TOPIC", "v1/gateway/telemetry")
GATEWAY_RPC_TOPIC: str = os.getenv("GATEWAY_RPC_TOPIC", "v1/gateway/rpc")
RPC_RESPONSE_PREFIX: str = os.getenv("RPC_RESPONSE_PREFIX", "v1/devices/me/rpc/response")
RPC_REQUEST_TOPIC: str = os.getenv("RPC_REQUEST_TOPIC", "v1/devices/me/rpc/request/+")
#2 Cấu hình serial 
SERIAL_PORT: str = os.getenv("SERIAL_PORT", "auto")
BAUD_RATE: int = int(os.getenv("SERIAL_BAUDRATE", "115200"))
SERIAL_TIMEOUT :int = int(os.getenv("SERIAL_TIMEOUT","1"))
MAX_LINE_SIZE :int = int(os.getenv("MAX_LINE_SIZE",1024))

#3 Cấu hình Local Dashboard
DASHBOARD_HOST: str = os.getenv("DASHBOARD_HOST", "0.0.0.0")
DASHBOARD_PORT: int = int(os.getenv("DASHBOARD_PORT", "8000"))

# System
DEVICE_NAME = "SMART_GRANARY"
DEBUG_MODE = True
PROTOCOL_VERSION :int = int(os.getenv("PROTOCOL_VERSION","1")) 


# Storage
DATABASE_PATH = "data/granary.db"

# AI
AI_ENABLED = True

# ACK- Return config - cấu hình gửi lại khi không nhận được ACK
RETRY_COMMAND_CONFIG = {
    "enabled": True,          # Cờ bật/tắt tính năng tự động gửi lại khi quá hạn ACK
    "max_retries": 3,         # Số lần gửi lại tối đa trước khi bỏ cuộc hẳn
    "ttl_seconds": 5,         # Thời gian chờ ACK cho mỗi lần thử (giây)
}

# OTA
OTA_CONFIG = {
    "chunk_size":192,         
    "ack_timeout_s": 5,        # Thời gian chờ ACK cho mỗi gói OTA
    "begin_timeout_s": 10,     # Thời gian chờ xóa Flash khi bắt đầu OTA
    "download_dir": "data/firmware",
}