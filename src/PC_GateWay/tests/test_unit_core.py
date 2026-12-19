import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import CommandManager, Dispatcher, HealthMonitor, Pipeline
from app.models import CommandAck, ResponseStatus
from app.storage import CommandRepository, Database, TelemetryRepository


class DummySerial:
    def __init__(self) -> None:
        self.sent: list[str] = []

    def send(self, raw: str) -> bool:
        self.sent.append(raw)
        return True


class TestCoreModules(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db = Database()
        self.db.db_dir = Path(self._tmpdir.name)
        self.db.db_path = self.db.db_dir / "test_core.db"
        self.db.connect()
        self.db.initialize()
        self.telemetry_repo = TelemetryRepository(self.db)
        self.command_repo = CommandRepository(self.db)

    def tearDown(self):
        if self.db.connection is not None:
            self.db.connection.close()
        self._tmpdir.cleanup()

    def test_dispatcher_isolates_handler_errors(self):
        dispatcher = Dispatcher()
        received = []

        def broken_handler(_payload):
            raise RuntimeError("boom")

        def healthy_handler(payload):
            received.append(payload)

        dispatcher.register("evt", broken_handler)
        dispatcher.register("evt", healthy_handler)
        dispatcher.dispatch("evt", {"ok": True})
        self.assertEqual(received, [{"ok": True}])

    def test_pipeline_process_and_deduplicate(self):
        dispatcher = Dispatcher()
        events = []
        dispatcher.register("telemetry_received", events.append)

        pipeline = Pipeline(
            telemetry_repository=self.telemetry_repo,
            dispatcher=dispatcher,
        )
        raw = json.dumps(
            {
                "type": "telemetry",
                "version": 1,
                "gateway_id": "gw-01",
                "node_id": "outdoor-01",
                "sequence": 1,
                "timestamp": "2026-12-17T10:00:00Z",
                "data": {"temperature_out": 28.0, "humidity_out": 60.0},
            }
        )
        first = pipeline.process(raw)
        dup = pipeline.process(raw)
        bad = pipeline.process("{bad json")

        self.assertIsNotNone(first)
        self.assertIsNone(dup)
        self.assertIsNone(bad)
        self.assertEqual(len(events), 1)

    def test_command_manager_send_and_ack(self):
        serial = DummySerial()
        mgr = CommandManager(serial_client=serial, command_repository=self.command_repo)
        cmd = mgr.send_command("grain-01", "fan.set", {"enabled": True})
        self.assertIsNotNone(cmd)
        self.assertEqual(len(serial.sent), 1)
        self.assertIn(cmd.command_id, mgr._pending_commands)

        ack = CommandAck(
            command_id=cmd.command_id,
            target_node_id="grain-01",
            status=ResponseStatus.ACKNOWLEDGED,
            timestamp=datetime.now(timezone.utc),
        )
        mgr.handle_ack(ack)
        self.assertNotIn(cmd.command_id, mgr._pending_commands)

    def test_health_monitor_register_and_offline_alert(self):
        dispatcher = MagicMock()
        hm = HealthMonitor(
            database=self.db,
            expected_nodes=["grain-01"],
            offline_timeout_s=10,
            dispatcher=dispatcher,
        )
        self.assertIn("grain-01", hm.expected_nodes)
        hm._last_seen["grain-01"] = datetime.now(timezone.utc) - timedelta(seconds=30)
        offline_nodes = hm.check_nodes()
        self.assertEqual(offline_nodes, ["grain-01"])

        self.assertFalse(hm._online_status["grain-01"])
        dispatcher.dispatch.assert_called()


if __name__ == "__main__":
    unittest.main()
