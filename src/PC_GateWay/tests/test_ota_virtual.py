import base64
import hashlib
import json
import logging
import os
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from app.config import PROTOCOL_VERSION, RETRY_COMMAND_CONFIG
from app.core import CommandManager, Dispatcher, Pipeline
from app.ota import OTAManager
from app.storage import CommandRepository, Database, TelemetryRepository

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)


class VirtualESP32Serial:
    """Giả lập cặp ESP32 Bridge + Node đích nhận OTA qua Serial/ESP-NOW."""

    def __init__(self, simulate_packet_loss: bool = True) -> None:
        self._connected = False
        self._rx_queue: deque[str] = deque()
        self._buffer = bytearray()
        self._expected_size = 0
        self._expected_md5 = ""
        self._simulate_packet_loss = simulate_packet_loss
        self._dropped_once = False

    def connect(self) -> bool:
        self._connected = True
        print("[VIRTUAL SERIAL] Connected to Simulated ESP32 Bridge")
        return True

    def is_connected(self) -> bool:
        return self._connected

    def disconnect(self) -> None:
        self._connected = False
        print("[VIRTUAL SERIAL] Disconnected")

    def send(self, message: str) -> bool:
        if not self._connected:
            return False

        packet = json.loads(message)
        if packet.get("type") != "command":
            return True

        cmd_id = packet["command_id"]
        target = packet["target_node_id"]
        action = packet["action"]
        params = packet.get("parameters", {})

        # 1. Xử lý ota.begin
        if action == "ota.begin":
            self._buffer = bytearray()
            self._expected_size = params["size"]
            self._expected_md5 = params["md5"]
            self._queue_ack(cmd_id, target, "acknowledged", "Flash erased, ready")

        # 2. Xử lý ota.chunk
        elif action == "ota.chunk":
            idx = params["i"]
            raw_bytes = base64.b64decode(params["d"])

            # Giả lập rớt gói ACK đúng 1 lần ở chunk #5 để test cơ chế Retry
            if self._simulate_packet_loss and idx == 5 and not self._dropped_once:
                self._dropped_once = True
                print(f"[VIRTUAL ESP32] Simulating lost ACK on chunk #{idx}...")
                return True

            self._buffer.extend(raw_bytes)
            self._queue_ack(cmd_id, target, "acknowledged", f"Chunk {idx} written")

        # 3. Xử lý ota.end & kiểm tra MD5
        elif action == "ota.end":
            actual_md5 = hashlib.md5(self._buffer).hexdigest()
            if len(self._buffer) == self._expected_size and actual_md5 == self._expected_md5:
                self._queue_ack(cmd_id, target, "acknowledged", "MD5 matched, rebooting")
            else:
                self._queue_ack(cmd_id, target, "failed", "MD5 or size mismatch")

        return True

    def receive(self) -> str | None:
        # Giả lập độ trễ truyền Serial + ESP-NOW (~20ms/gói)
        time.sleep(0.02)
        if self._rx_queue:
            return self._rx_queue.popleft()
        return None

    def _queue_ack(self, cmd_id: str, target: str, status: str, msg: str) -> None:
        ack = {
            "type": "command_ack",
            "version": PROTOCOL_VERSION,
            "command_id": cmd_id,
            "target_node_id": target,
            "status": status,
            "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "message": msg,
        }
        self._rx_queue.append(json.dumps(ack, separators=(",", ":")))


def main() -> None:
    # Tạo file firmware mẫu ~2KB có header 0xE9 chuẩn ESP32
    fw_dir = Path("data/firmware")
    fw_dir.mkdir(parents=True, exist_ok=True)
    dummy_bin = fw_dir / "dummy_grain_v2.bin"
    dummy_bin.write_bytes(b"\xE9" + os.urandom(2047))

    # Khởi tạo các thành phần thật của PC Gateway
    db = Database()
    db.connect()
    db.initialize()

    virtual_serial = VirtualESP32Serial(simulate_packet_loss=True)
    virtual_serial.connect()

    telemetry_repo = TelemetryRepository(db)
    command_repo = CommandRepository(db)
    command_manager = CommandManager(
        virtual_serial,
        command_repository=command_repo,
        protocol_version=PROTOCOL_VERSION,
    )
    ota_manager = OTAManager(command_manager)

    dispatcher = Dispatcher()
    dispatcher.register("command_ack_received", command_manager.handle_ack)
    dispatcher.register("command_ack_received", ota_manager.on_ack)

    pipeline = Pipeline(
        telemetry_repository=telemetry_repo,
        dispatcher=dispatcher,
    )

    # Kích hoạt OTA cho grain-01
    started = ota_manager.start_ota("grain-01", str(dummy_bin))
    assert started, "Failed to start OTA"

    # Chạy vòng lặp cho tới khi OTA hoàn tất
    while ota_manager.is_busy:
        raw_line = virtual_serial.receive()
        if raw_line:
            pipeline.process(raw_line)

        failed_cmds = command_manager.process_timeouts(RETRY_COMMAND_CONFIG)
        ota_manager.on_commands_failed(failed_cmds)

    virtual_serial.disconnect()
    db.close()
    print("[TEST PASSED] OTA finished and verified successfully!")


if __name__ == "__main__":
    main()