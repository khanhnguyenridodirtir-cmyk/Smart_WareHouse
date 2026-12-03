import json
import logging
from datetime import datetime, timezone

from app.ai.controller import AIController
from app.config import PROTOCOL_VERSION
from app.core import CommandManager, Dispatcher, HealthMonitor, Pipeline
from app.models.ai_result import AIResult
from app.storage import CommandRepository, Database, TelemetryRepository

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger("test.ai_pipeline")


class DummySerial:
    """Giả lập cổng Serial để hứng và kiểm tra các lệnh fan.on / fan.off từ AI."""

    def __init__(self) -> None:
        self.sent_commands: list[dict] = []

    def is_connected(self) -> bool:
        return True

    def send(self, message: str) -> bool:
        packet = json.loads(message)
        if packet.get("type") == "command":
            self.sent_commands.append(packet)
            logger.warning(
                "[SERIAL TX] Command -> target=%s | action=%s | params=%s",
                packet["target_node_id"],
                packet["action"],
                packet.get("parameters"),
            )
        return True


def make_telemetry(node_id: str, seq: int, data: dict) -> str:
    packet = {
        "type": "telemetry",
        "version": PROTOCOL_VERSION,
        "gateway_id": "gw-01",
        "node_id": node_id,
        "sequence": seq,
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "data": data,
    }
    return json.dumps(packet, separators=(",", ":"))


def main() -> None:
    db = Database()
    assert db.connect() and db.initialize(), "Cannot initialize database"

    dummy_serial = DummySerial()
    telemetry_repo = TelemetryRepository(db)
    command_repo = CommandRepository(db)

    dispatcher = Dispatcher()
    command_manager = CommandManager(
        dummy_serial,
        command_repository=command_repo,
        protocol_version=PROTOCOL_VERSION,
    )
    health_monitor = HealthMonitor(
        database=db,
        expected_nodes=["outdoor-01", "grain-01"],
        offline_timeout_s=15,
        dispatcher=dispatcher,
    )
    # Đặt fan_cooldown_s=0 để test liên tiếp nhiều kịch bản không phải chờ
    ai_controller = AIController(
        command_manager=command_manager,
        health_monitor=health_monitor,
        dispatcher=dispatcher,
        fan_cooldown_s=0,
    )

    evaluated_history: list[AIResult] = []

    def on_ai_evaluated(event: dict) -> None:
        res: AIResult = event["result"]
        evaluated_history.append(res)
        logger.info(
            "[AI RESULT] node=%s | risk=%s (%d) | SSL=%.1f days | EMC=%.2f%% | "
            "AH_in=%.2f vs AH_out=%s | fan_rec=%s | sim=%s | reason='%s'",
            res.node_id,
            res.mold_risk_label,
            res.mold_risk_level,
            res.ssl_days,
            res.emc,
            res.ah_in,
            res.ah_out,
            res.fan_recommended,
            res.is_simulated,
            res.reason,
        )

    dispatcher.register("telemetry_received", health_monitor.on_telemetry)
    dispatcher.register("telemetry_received", ai_controller.on_telemetry)
    dispatcher.register("ai_evaluated", on_ai_evaluated)

    pipeline = Pipeline(
        telemetry_repository=telemetry_repo,
        dispatcher=dispatcher,
    )

    try:
        # ------------------------------------------------------------------
        # KỊCH BẢN 1: Lúa khô an toàn + kiểm tra lọc lỗi đầu dò -127°C
        # ------------------------------------------------------------------
        logger.info("=== CASE 1: Normal dry warehouse + -127 sensor fallback ===")
        pipeline.process(
            make_telemetry("outdoor-01", 1, {"temperature_out": 30.0, "humidity_out": 55.0})
        )
        pipeline.process(
            make_telemetry(
                "grain-01",
                1,
                {
                    "temperature": 29.5,
                    "humidity": 52.0,
                    "temperature_object": -127,  # Giả lập lỗi cảm biến DS18B20
                    "air_quality": 250,
                    "fan_status": "OFF",
                },
            )
        )
        res1 = evaluated_history[-1]
        assert res1.mold_risk_level == 0, f"Expected SAFE (0), got {res1.mold_risk_level}"
        assert res1.fan_recommended is False
        assert len(dummy_serial.sent_commands) == 0

        # ------------------------------------------------------------------
        # KỊCH BẢN 2: Bấm nút giả lập tăng nhiệt/ẩm đột ngột -> Bật quạt
        # ------------------------------------------------------------------
        logger.info("=== CASE 2: Dashboard Simulation Button (Hot & Humid Spike) ===")
        sim_res = ai_controller.set_simulation(
            "grain-01",
            {
                "temperature": 35.5,
                "humidity": 82.0,
                "temperature_object": 39.2,
                "air_quality": 1650,
                "temp_rate": 0.45,
            },
        )
        assert sim_res is not None
        assert sim_res.is_simulated is True
        assert sim_res.mold_risk_level == 2, f"Expected DANGER (2), got {sim_res.mold_risk_level}"
        assert sim_res.fan_recommended is True
        assert dummy_serial.sent_commands[-1]["action"] == "fan.on"

        # Tắt chế độ giả lập để quay về cảm biến thật
        ai_controller.set_simulation("grain-01", None)

        # ------------------------------------------------------------------
        # KỊCH BẢN 3: Kho ẩm có nguy cơ mốc nhưng ngoài trời mưa ẩm hơn -> Khóa quạt
        # ------------------------------------------------------------------
        logger.info("=== CASE 3: Mold risk inside, but outdoor is more humid (Interlock) ===")
        pipeline.process(
            make_telemetry("outdoor-01", 2, {"temperature_out": 31.0, "humidity_out": 95.0})
        )
        pipeline.process(
            make_telemetry(
                "grain-01",
                2,
                {
                    "temperature": 32.0,
                    "humidity": 82.0,
                    "temperature_object": 34.2,
                    "air_quality": 950,
                    "fan_status": "OFF",
                },
            )
        )
        res3 = evaluated_history[-1]
        assert res3.mold_risk_level >= 1, "Expected WARNING or DANGER"
        assert res3.fan_recommended is False, "Fan must be locked when outdoor AH >= indoor AH"

        print("\n[TEST PASSED] All AI prediction, simulation button, and fan interlock cases passed!")

    finally:
        db.close()


if __name__ == "__main__":
    main()