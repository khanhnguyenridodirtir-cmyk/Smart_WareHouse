import base64
import hashlib
import logging
import math
import urllib.request
from enum import Enum
from pathlib import Path
from typing import Optional

from app.config.setting import OTA_CONFIG
from app.models import Command, CommandAck, ResponseStatus

logger = logging.getLogger(__name__)


class OTAState(str, Enum):
    IDLE = "idle"
    SENDING_BEGIN = "sending_begin"
    SENDING_CHUNKS = "sending_chunks"
    SENDING_END = "sending_end"


class OTAManager:
    """
    Non-blocking Stop-and-Wait OTA firmware manager over Serial -> ESP-NOW.
    """

    def __init__(self, command_manager, config: dict = OTA_CONFIG) -> None:
        self.command_manager = command_manager
        self.chunk_size: int = config.get("chunk_size", 180)
        self.ack_timeout_s: int = config.get("ack_timeout_s", 5)
        self.begin_timeout_s: int = config.get("begin_timeout_s", 10)

        project_root = Path(__file__).resolve().parents[2]
        self.download_dir = project_root / config.get("download_dir", "data/firmware")

        self.state: OTAState = OTAState.IDLE
        self.target_node_id: Optional[str] = None
        self.firmware_bytes: bytes = b""
        self.md5_hash: str = ""
        self.total_chunks: int = 0
        self.current_chunk_idx: int = 0
        self.active_command_id: Optional[str] = None
        self.last_result: Optional[str] = None
        self.last_target_node_id: Optional[str] = None
        self.last_message: str = ""
        self.last_total_chunks: int = 0

    @property
    def is_busy(self) -> bool:
        return self.state != OTAState.IDLE

    def start_ota(self, target_node_id: str, firmware_source: str) -> bool:
        """
        Bắt đầu tiến trình OTA từ đường dẫn file .bin cục bộ hoặc URL (http/https).
        """
    #B1   : Xem xét kênh có sẳn sàng để truyền ko
    #B1.1 : Kênh bận thì không truyền
        if self.is_busy:
            logger.warning(
                "OTA is already in progress for node %s (state=%s)",
                self.target_node_id,
                self.state.value,
            )
            return False

        try:
    #B2  : Lấy mã nguồn firmware         
            data = self._load_firmware(firmware_source)
        except Exception as error:
            logger.error("Failed to load firmware from '%s': %s", firmware_source, error)
            return False
    #B3 : Kiểm tra source có phải đặc trưng file nhị phân không
        # Kiểm tra Magic Byte 0xE9 đặc trưng của file nhị phân ESP32
        if len(data) < 16 or data[0] != 0xE9:
            logger.error("Invalid ESP32 firmware binary (missing 0xE9 magic header)")
            return False
    #B4 : Cấu hình gửi
        self.target_node_id = target_node_id
        self.firmware_bytes = data
        self.md5_hash = hashlib.md5(data).hexdigest()
        self.total_chunks = math.ceil(len(data) / self.chunk_size)
        self.current_chunk_idx = 0
        self.last_result = None
        self.last_target_node_id = target_node_id
        self.last_message = ""
        self.last_total_chunks = self.total_chunks

        logger.info(
            "Starting OTA for %s: size=%d bytes, chunks=%d, md5=%s",
            target_node_id,
            len(data),
            self.total_chunks,
            self.md5_hash,
        )
    # B5 Kết thúc bằng việc bắt đầu gửi
        return self._send_begin()

    def _load_firmware(self, source: str) -> bytes:
        cleaned = str(source or "").strip().strip('"').strip("'").strip()
        if cleaned.startswith(("http://", "https://")):
            self.download_dir.mkdir(parents=True, exist_ok=True)
            filename = Path(cleaned.split("?")[0]).name or "firmware_downloaded.bin"
            local_path = self.download_dir / filename

            logger.info("Downloading firmware from %s ...", cleaned)
            urllib.request.urlretrieve(cleaned, local_path)
            logger.info("Firmware downloaded to %s", local_path)
            return local_path.read_bytes()

        path = Path(cleaned)
        if not path.is_file():
            project_root = Path(__file__).resolve().parents[2]
            alt_path = project_root / cleaned
            if alt_path.is_file():
                path = alt_path
            else:
                raise FileNotFoundError(f"Firmware file not found: {cleaned}")
        return path.read_bytes()

    def _send_begin(self) -> bool:
    #B1 : Gửi đoạn đánh dấu bắt đầu gửi
        cmd = self.command_manager.send_command(
            target_node_id=self.target_node_id,
            action="ota.begin",
            parameters={
                "size": len(self.firmware_bytes),
                "chunks": self.total_chunks,
                "md5": self.md5_hash,
            },
            source="ota_manager",
            ttl_seconds=self.begin_timeout_s,
        )
    #B2 : Nếu cmd=Null nghĩa là tạo lệnh - gửi lệnh thất bại
        if cmd is None:
            self._finish_result("failed", "Failed to send ota.begin")
            self._reset()
            return False
    #B3  : Chuyển trạng thái thành bắt đầu gửi
        self.state = OTAState.SENDING_BEGIN
        self.active_command_id = cmd.command_id
        return True

    def _send_next_chunk(self) -> bool:
    #B1  : Xác định thông số chuck cần gửi
        start = self.current_chunk_idx * self.chunk_size
        end = start + self.chunk_size
        raw_chunk = self.firmware_bytes[start:end]
        encoded_chunk = base64.b64encode(raw_chunk).decode("ascii")
    #B2  : Tạo lệnh gửi nếu lệnh gửi
        cmd = self.command_manager.send_command(
            target_node_id=self.target_node_id,
            action="ota.chunk",
            parameters={
                "i": self.current_chunk_idx,
                "d": encoded_chunk,
            },
            source="ota_manager",
            ttl_seconds=self.ack_timeout_s,
        )
    #B3  : Xác thực xem có tạo lệnh gửi được không
        if cmd is None:
            logger.error("Failed to send OTA chunk %d/%d", self.current_chunk_idx + 1, self.total_chunks)
            self._finish_result("failed", f"Failed to send chunk {self.current_chunk_idx + 1}/{self.total_chunks}")
            self._reset()
            return False
    #B4  : Chuyển trạng thái là đang gửi
        self.state = OTAState.SENDING_CHUNKS
        self.active_command_id = cmd.command_id

    #B4.1 : Log và thêm phần tiến độ ra log
        # In tiến độ mỗi 10% hoặc ở gói đầu/cuối
        step = max(1, self.total_chunks // 10)
        if self.current_chunk_idx % step == 0 or self.current_chunk_idx == self.total_chunks - 1:
            percent = ((self.current_chunk_idx + 1) / self.total_chunks) * 100
            logger.info(
                "OTA progress [%s]: %d/%d (%.1f%%)",
                self.target_node_id,
                self.current_chunk_idx + 1,
                self.total_chunks,
                percent,
            )
        return True
    
    def _send_end(self) -> bool:
    #B1  : Gửi lệnh đánh dấu kết thúc
        cmd = self.command_manager.send_command(
            target_node_id=self.target_node_id,
            action="ota.end",
            parameters={"md5": self.md5_hash},
            source="ota_manager",
            ttl_seconds=self.begin_timeout_s,
        )
    #B2  : Xác thực việt tạo lệnh
        if cmd is None:
            self._finish_result("failed", "Failed to send ota.end")
            self._reset()
            return False
    #B3 :  Chỉnh chế độ và thoát
        self.state = OTAState.SENDING_END
        self.active_command_id = cmd.command_id
        return True

    def on_ack(self, ack: CommandAck) -> None:
        """
        Callback đăng ký vào Dispatcher cho sự kiện 'command_ack_received'.
         Liên tục xem ACK có gửi về không để tiếp tục gửi hay gửi gói tiếp theo
        """
        if not self.is_busy or ack.command_id != self.active_command_id:
            return

        if ack.status != ResponseStatus.ACKNOWLEDGED:
            err_msg = ack.message or "Node rejected OTA packet"
            logger.error(
                "OTA aborted on %s at state=%s: %s",
                self.target_node_id,
                self.state.value,
                err_msg,
            )
            self._finish_result("failed", err_msg)
            self._reset()
            return

        if self.state == OTAState.SENDING_BEGIN:
            self.current_chunk_idx = 0
            self._send_next_chunk()

        elif self.state == OTAState.SENDING_CHUNKS:
            self.current_chunk_idx += 1
            if self.current_chunk_idx < self.total_chunks:
                self._send_next_chunk()
            else:
                self._send_end()

        elif self.state == OTAState.SENDING_END:
            logger.info(
                "OTA COMPLETED successfully on %s! Node is rebooting.",
                self.target_node_id,
            )
            self._finish_result("completed", ack.message or "MD5 matched, rebooting")
            self._reset()

    def on_commands_failed(self, failed_commands: list[Command]) -> None:
        """
        Hủy phiên OTA nếu gói hiện tại hết lượt retry mà vẫn không có ACK.
        """
        if not self.is_busy:
            return

        for cmd in failed_commands:
            if cmd.command_id == self.active_command_id:
                logger.error(
                    "OTA aborted on %s: command %s timed out after retries",
                    self.target_node_id,
                    cmd.command_id,
                )
                self._finish_result("failed", "Timed out after retries")
                self._reset()
                break

    def _finish_result(self, result: str, message: str) -> None:
        self.last_result = result
        self.last_target_node_id = self.target_node_id
        self.last_message = message
        self.last_total_chunks = self.total_chunks

    def _reset(self) -> None:
        self.state = OTAState.IDLE
        self.target_node_id = None
        self.firmware_bytes = b""
        self.md5_hash = ""
        self.total_chunks = 0
        self.current_chunk_idx = 0
        self.active_command_id = None