import logging
import threading
import time

from app.dashboard import Dashboard_CUC
from app.ai.controller import AIController
from app.communication.serial_client import SerialPC
from app.config import (
    DEBUG_MODE,
    PROTOCOL_VERSION,
    DASHBOARD_HOST,
    DASHBOARD_PORT,
    RETRY_COMMAND_CONFIG,
    COREIOT_ACCESS_TOKEN,
    COREIOT_HOST,
    COREIOT_PORT,
)
from app.core import (
    CommandManager,
    Dispatcher,
    HealthMonitor,
    HookManager,
    Pipeline,
    DataflowTraffic,
)
from app.ota import OTAManager
from app.storage import CommandRepository, Database, TelemetryRepository
from app.cloud import (
    CoreIoT_CUC
)
logging.basicConfig(
    level=logging.DEBUG if DEBUG_MODE else logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger("gateway.main")


def start_cli_trigger(ota_manager: OTAManager, ai_controller: AIController) -> None:
    def _listen() -> None:
        while True:
            try:
                cmd = input().strip().lower()
                if cmd == "ota":
                    ota_manager.start_ota("grain-01", "data/firmware/grain_v2.bin")
                elif cmd == "sim on":
                    ai_controller.set_simulation(
                        "grain-01",
                        enabled=True,
                        overrides={
                            "temperature": 34.0,
                            "humidity": 88.0,
                            "temperature_object": 37.5,
                            "air_quality": 1100,
                        },
                    )
                elif cmd == "sim off":
                    ai_controller.set_simulation("grain-01", enabled=False)
            except EOFError:
                break
            except Exception as exc:
                logger.error("[CLI] Command error: %s", exc)

    thread = threading.Thread(target=_listen, daemon=True)
    thread.start()

def bind_ai_alert_listener(dispatcher: Dispatcher, command_manager: CommandManager) -> None:
    last_risk_level: int | None = None

    def _on_ai_evaluated(event: dict) -> None:
        nonlocal last_risk_level
        result = event.get("result")
        if result is None:
            return

        if result.mold_risk_level != last_risk_level:
            last_risk_level = result.mold_risk_level
            logger.info(
                "[ALERT] Risk changed -> %s (%d). Sending alert.set to gateway.",
                result.mold_risk_label,
                result.mold_risk_level,
            )
            command_manager.send_command(
                target_node_id="gateway",
                action="alert.set",
                parameters=result.to_alert_params(),
            )

    dispatcher.register("ai_evaluated", _on_ai_evaluated)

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

    registered_nodes = db.list_registered_nodes("grain")
    expected_nodes = ["outdoor-01"] + [n["node_id"] for n in registered_nodes]
    health_monitor = HealthMonitor(
        database=db,
        expected_nodes=expected_nodes,
        offline_timeout_s=15,
        dispatcher=dispatcher,
    )

    # Khởi tạo bộ điều khiển AI
    dataflow_traffic = DataflowTraffic(default_manual_hold_s=120)

    ai_controller = AIController(
        command_manager=command_manager,
        health_monitor=health_monitor,
        dispatcher=dispatcher,
        dataflow_traffic=dataflow_traffic
    )
    coreiot_cuc = CoreIoT_CUC(
        access_token=COREIOT_ACCESS_TOKEN,
        hostname=COREIOT_HOST,
        port=COREIOT_PORT,
        command_manager=command_manager,
        dataflow_traffic=dataflow_traffic,
        ota_manager=ota_manager,
        ai_controller=ai_controller,
    )
    coreiot_cuc.attach_dispatcher(dispatcher)
    if COREIOT_ACCESS_TOKEN:
        coreiot_cuc.start()
    else:
        logger.warning("[CoreIoT] Chưa cấu hình COREIOT_ACCESS_TOKEN -> chạy chế độ Local Dashboard only.")
    dashboard_cuc = Dashboard_CUC(
        command_manager=command_manager,
        dataflow_traffic=dataflow_traffic,
        ota_manager=ota_manager,
        ai_controller=ai_controller,
        health_monitor=health_monitor,
        serial_client=serial_client,
        cloud_cuc=coreiot_cuc,
        database=db,
        host=DASHBOARD_HOST,
        port=DASHBOARD_PORT,
    )
    dashboard_cuc.attach_dispatcher(dispatcher)
    dashboard_cuc.start()
    # Đăng ký luồng xử lý sự kiện vào Dispatcher
    dispatcher.register("command_ack_received", command_manager.handle_ack)
    dispatcher.register("command_ack_received", ota_manager.on_ack)
    dispatcher.register("telemetry_received", health_monitor.on_telemetry)
    dispatcher.register("telemetry_received", ai_controller.on_telemetry)

    # In kết quả dự đoán AI mỗi khi grain-01 gửi dữ liệu
    dispatcher.register(
        "ai_evaluated",
        lambda event: logger.info(
            "[AI] node=%s | risk=%s (%d) | SSL=%.1f days | EMC=%.2f%% | fan_rec=%s | %s",
            event["result"].node_id,
            event["result"].mold_risk_label,
            event["result"].mold_risk_level,
            event["result"].ssl_days,
            event["result"].emc,
            event["result"].fan_recommended,
            event["result"].reason,
        ),
    )

    # Tự động cập nhật đèn giao thông và còi trên Gateway theo kết quả AI
    bind_ai_alert_listener(dispatcher, command_manager)

    hooks.register(
        "telemetry_received",
        lambda event: logger.info("Hook notified: new data from %s", event["telemetry"].device_id),
    )

    pipeline = Pipeline(
        telemetry_repository=telemetry_repo,
        dispatcher=dispatcher,
        hooks=hooks,
    )
    return (
                db, serial_client, 
                pipeline, command_manager, ota_manager, health_monitor, 
                ai_controller,
                coreiot_cuc,
                dashboard_cuc,
            )

def run():
    db, serial_client, pipeline, command_manager, ota_manager, health_monitor, ai_controller,coreiot_cuc, dashboard_cuc = setup()

    try:
        start_cli_trigger(ota_manager, ai_controller)
        while True:
            if not serial_client.is_connected():
                if not serial_client.connect():
                    time.sleep(2)
                    continue

            raw_line = serial_client.receive()
            if raw_line:
                pipeline.process(raw_line)

            health_monitor.check_nodes()
            failed_commands = command_manager.process_timeouts()
            ota_manager.on_commands_failed(failed_commands)
            coreiot_cuc.process_timeouts(failed_commands)
    except KeyboardInterrupt:
        logger.info("Shutting down PC Gateway...")
    finally:
        serial_client.disconnect()
        coreiot_cuc.stop()
        dashboard_cuc.stop()
        db.close()


if __name__ == "__main__":
    run()