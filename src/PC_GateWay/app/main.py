import logging
import time
import threading

from app.communication.serial_client import SerialPC
from app.config import (
    DEBUG_MODE, 
    PROTOCOL_VERSION,
    RETRY_COMMAND_CONFIG
)
from app.core import (
    Dispatcher,
    CommandManager,
    HookManager,
    HealthMonitor,
    Pipeline
)
from app.storage import CommandRepository, Database, TelemetryRepository
from app.ota import OTAManager
logging.basicConfig(
    level=logging.DEBUG if DEBUG_MODE else logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger("gateway.main")

def start_cli_trigger(ota_manager) -> None:
    def _listen() -> None:
        while True:
            cmd = input().strip().lower()
            if cmd == "ota":
                ota_manager.start_ota("grain-01", "data/firmware/grain_v2.bin")

    thread = threading.Thread(target=_listen, daemon=True)
    thread.start()

def setup():
    db = Database()
    if not db.connect() or not db.initialize():
        raise RuntimeError("Cannot initialize SQLite database")
    serial_client = SerialPC()
    telemetry_repo = TelemetryRepository(db)
    command_repo = CommandRepository(db)
    command_manager = CommandManager(
        serial_client,
        command_repository=command_repo,
        protocol_version=PROTOCOL_VERSION,
    )
    ota_manager = OTAManager(command_manager)
    dispatcher = Dispatcher()
    hooks = HookManager()
    
    #health_monitor = HealthMonitor(
       # database=db,
      #  expected_nodes=["outdoor-01", "grain-01"],
     #   offline_timeout_s=15,
    #    dispatcher=dispatcher,
   # )
    # Đăng ký luồng xử lý sự kiện vào Dispatcher
    dispatcher.register("command_ack_received", command_manager.handle_ack)
    dispatcher.register("command_ack_received", ota_manager.on_ack)
    #dispatcher.register("telemetry_received", health_monitor.on_telemetry)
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
    return db, serial_client, pipeline, command_manager ,ota_manager #,health_monitor"


def run():
    db, serial_client, pipeline, command_manager , ota_manager = setup() #''', health_monitor''' 

    try:
        start_cli_trigger(ota_manager)
        while True:
            if not serial_client.is_connected():
                if not serial_client.connect():
                    time.sleep(2)
                    continue

            raw_line = serial_client.receive()
            if raw_line:
                result = pipeline.process(raw_line)

                # Test thử phản xạ tự động: nếu nhiệt độ hạt > 35°C -> gửi lệnh bật quạt
                if getattr(result, "temperature_object", 0) > 35.0 and getattr(result, "fan_status", "") == "OFF":
                    command_manager.send_command(
                        target_node_id=result.device_id,
                        action="fan.set",
                        parameters={"enabled": True, "duration_s": 300},
                        source="threshold_test",
                    )
           # health_monitor.check_nodes()  
            failed_commands = command_manager.process_timeouts(RETRY_COMMAND_CONFIG)
            ota_manager.on_commands_failed(failed_commands)
    except KeyboardInterrupt:
        logger.info("Shutting down PC Gateway...")
    finally:
        serial_client.disconnect()
        db.close()


if __name__ == "__main__":
    run()