import json
import logging
import time
from datetime import datetime, timezone

from app.config import PROTOCOL_VERSION
from app.core import Dispatcher, HealthMonitor, Pipeline
from app.storage import Database, TelemetryRepository

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger("test.health_monitor")


def make_telemetry_json(node_id: str, sequence: int) -> str:
    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    if node_id == "outdoor-01":
        data = {"temperature_out": 30.5, "humidity_out": 65.0}
    else:
        data = {
            "temperature": 33.0,
            "humidity": 76.0,
            "temperature_object": 34.2,
            "air_quality": 45.0,
            "fan_status": "OFF",
        }

    packet = {
        "type": "telemetry",
        "version": PROTOCOL_VERSION,
        "gateway_id": "gw-01",
        "node_id": node_id,
        "sequence": sequence,
        "timestamp": now_iso,
        "data": data,
    }
    return json.dumps(packet, separators=(",", ":"))


def get_latest_alert(db: Database, node_id: str) -> dict | None:
    cursor = db.connection.cursor()
    cursor.execute(
        """
        SELECT id, node_id, severity, message, timestamp, resolved
        FROM alerts
        WHERE node_id = ?
        ORDER BY id DESC
        LIMIT 1
        """,
        (node_id,),
    )
    row = cursor.fetchone()
    if row is None:
        return None
    cols = [desc[0] for desc in cursor.description]
    return dict(zip(cols, row))


def main() -> None:
    db = Database()
    assert db.connect() and db.initialize(), "Cannot connect/init database"

    telemetry_repo = TelemetryRepository(db)
    dispatcher = Dispatcher()

    # Đặt timeout = 3 giây để test nhanh
    health_monitor = HealthMonitor(
        database=db,
        expected_nodes=["outdoor-01", "grain-01"],
        offline_timeout_s=3,
        dispatcher=dispatcher,
    )

    status_events: list[dict] = []

    def on_status_changed(event: dict) -> None:
        status_events.append(event)
        state_str = "ONLINE" if event["online"] else "OFFLINE"
        logger.warning("[EVENT] node_status_changed: %s -> %s", event["node_id"], state_str)

    dispatcher.register("telemetry_received", health_monitor.on_telemetry)
    dispatcher.register("node_status_changed", on_status_changed)

    pipeline = Pipeline(
        telemetry_repository=telemetry_repo,
        dispatcher=dispatcher,
    )

    try:
        # ---------------------------------------------------------
        # Giai đoạn 1: Cả 2 node đều gửi dữ liệu bình thường
        # ---------------------------------------------------------
        logger.info("--- PHASE 1: Both nodes sending telemetry ---")
        pipeline.process(make_telemetry_json("outdoor-01", sequence=1))
        pipeline.process(make_telemetry_json("grain-01", sequence=1))
        health_monitor.check_nodes()

        assert health_monitor.is_node_online("outdoor-01") is True
        assert health_monitor.is_node_online("grain-01") is True
        logger.info("Statuses: %s", health_monitor.get_all_statuses())

        # ---------------------------------------------------------
        # Giai đoạn 2: outdoor-01 mất tín hiệu quá 3s, grain-01 vẫn gửi đều
        # ---------------------------------------------------------
        logger.info("--- PHASE 2: Simulating outdoor-01 connection drop (waiting 3.5s) ---")
        time.sleep(2.0)
        pipeline.process(make_telemetry_json("grain-01", sequence=2))
        health_monitor.check_nodes()

        time.sleep(1.6)
        pipeline.process(make_telemetry_json("grain-01", sequence=3))
        newly_offline = health_monitor.check_nodes()

        assert "outdoor-01" in newly_offline, "Expected outdoor-01 to be marked OFFLINE"
        assert health_monitor.is_node_online("outdoor-01") is False
        assert health_monitor.is_node_online("grain-01") is True

        alert_record = get_latest_alert(db, "outdoor-01")
        assert alert_record is not None and alert_record["resolved"] == 0
        logger.info("DB Alert created (resolved=0): %s", alert_record)

        # ---------------------------------------------------------
        # Giai đoạn 3: outdoor-01 kết nối lại -> tự động khôi phục & đóng cảnh báo
        # ---------------------------------------------------------
        logger.info("--- PHASE 3: outdoor-01 reconnects ---")
        pipeline.process(make_telemetry_json("outdoor-01", sequence=2))
        health_monitor.check_nodes()

        assert health_monitor.is_node_online("outdoor-01") is True
        resolved_alert = get_latest_alert(db, "outdoor-01")
        assert resolved_alert is not None and resolved_alert["resolved"] == 1
        logger.info("DB Alert resolved (resolved=1): %s", resolved_alert)

        assert len(status_events) == 2
        print("\n[TEST PASSED] HealthMonitor detected offline, saved alert, and auto-resolved on recovery!")

    finally:
        db.close()


if __name__ == "__main__":
    main()