import logging
import time

from app.communication.serial_client import SerialPC
from app.config import DEBUG_MODE, PROTOCOL_VERSION
from app.core.command_manager import CommandManager
from app.core.dispatcher import Dispatcher
from app.core.hooks import HookManager
from app.core.pipeline import Pipeline
from app.storage.database import Database
from app.storage.telemetry_repository import TelemetryRepository

logging.basicConfig(
    level=logging.DEBUG if DEBUG_MODE else logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger("gateway.main")


def bootstrap():
    db = Database()
    if not db.connect() or not db.initialize():
        raise RuntimeError("Cannot initialize SQLite database")

    telemetry_repo = TelemetryRepository(db)
    serial_client = SerialPC()
    dispatcher = Dispatcher()
    hooks = HookManager()
    command_manager = CommandManager(serial_client, protocol_version=PROTOCOL_VERSION)

    # Đăng ký luồng xử lý sự kiện vào Dispatcher
    dispatcher.register("command_ack_received", command_manager.handle_ack)

    # Ví dụ gắn 1 hook theo dõi telemetry nhận được
    hooks.register(
        "telemetry_received",
        lambda event: logger.info("Hook notified: new data from %s", event["telemetry"].device_id),
    )

    pipeline = Pipeline(
        telemetry_repository=telemetry_repo,
        dispatcher=dispatcher,
        hooks=hooks,
    )
    return db, serial_client, pipeline, command_manager


def run():
    db, serial_client, pipeline, command_manager = bootstrap()

    try:
        while True:
            if not serial_client.is_connected():
                if not serial_client.connect():
                    time.sleep(2)
                    continue

            raw_line = serial_client.receive()
            if raw_line:
                result = pipeline.process(raw_line)

                # Test thử phản xạ tự động: nếu nhiệt độ hạt > 35°C -> gửi lệnh bật quạt
                if getattr(result, "temperature_object", 0) > 35.0:
                    command_manager.send_command(
                        target_node_id=result.device_id,
                        action="fan.set",
                        parameters={"enabled": True, "duration_s": 300},
                        source="threshold_test",
                    )

            command_manager.check_timeouts()

    except KeyboardInterrupt:
        logger.info("Shutting down PC Gateway...")
    finally:
        serial_client.disconnect()
        db.close()


if __name__ == "__main__":
    run()