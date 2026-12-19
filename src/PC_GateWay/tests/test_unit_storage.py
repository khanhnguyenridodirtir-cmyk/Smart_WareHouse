import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.models import Command, CommandAck, GrainTelemetry, ResponseStatus
from app.storage import CommandRepository, Database, TelemetryRepository


class TestStorageRepositories(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db = Database()
        self.db.db_dir = Path(self._tmpdir.name)
        self.db.db_path = self.db.db_dir / "test_unit.db"
        self.assertTrue(self.db.connect())
        self.assertTrue(self.db.initialize())
        self.telemetry_repo = TelemetryRepository(self.db)
        self.command_repo = CommandRepository(self.db)

    def tearDown(self):
        if self.db.connection is not None:
            self.db.connection.close()
        self._tmpdir.cleanup()

    def test_telemetry_save_and_get_latest(self):
        t = GrainTelemetry(
            device_id="grain-01",
            timestamp=datetime.now(timezone.utc),
            temperature=29.0,
            humidity=62.0,
            temperature_object=30.0,
            air_quality=350.0,
            fan_status="OFF",
        )
        row_id = self.telemetry_repo.save(t, gateway_id="gw-01", sequence=12)
        self.assertIsNotNone(row_id)

        latest = self.telemetry_repo.get_latest("grain-01")
        self.assertIsNotNone(latest)
        self.assertEqual(latest["node_id"], "grain-01")
        self.assertEqual(latest["sequence"], 12)
        self.assertEqual(latest["data"]["temperature_object"], 30.0)

    def test_command_save_and_ack_update(self):
        now = datetime.now(timezone.utc)
        cmd = Command(
            command_id="cmd-unit-001",
            target_node_id="grain-01",
            command_type="fan.set",
            payload={"enabled": True},
            source="unit_test",
            created_at=now,
            expires_at=now + timedelta(seconds=30),
        )
        self.command_repo.save_command(cmd)

        ack = CommandAck(
            command_id="cmd-unit-001",
            target_node_id="grain-01",
            status=ResponseStatus.ACKNOWLEDGED,
            timestamp=now,
            message="done",
        )
        self.command_repo.save_ack(ack)

        cursor = self.db.connection.cursor()
        cursor.execute("SELECT status FROM commands WHERE command_id = ?", ("cmd-unit-001",))
        row = cursor.fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row[0], ResponseStatus.ACKNOWLEDGED.value)


if __name__ == "__main__":
    unittest.main()
