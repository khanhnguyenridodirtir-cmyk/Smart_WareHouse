import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.dashboard.dashboard_transform import DashboardTransform
from app.models.ai_result import AIResult


class TestDashboardTransform(unittest.TestCase):
    def test_zone_lifecycle_and_updates(self):
        tf = DashboardTransform(max_history_points=10, max_command_logs=5)
        zone = tf.register_known_node("grain-01", visible=True)
        self.assertEqual(zone["node_id"], "grain-01")
        self.assertTrue(zone["visible"])

        tf.update_telemetry(
            "grain-01",
            {
                "temperature": 29.5,
                "temperature_object": 30.2,
                "humidity": 65.0,
                "air_quality": 420.0,
                "fan_status": "ON",
            },
        )
        tf.update_telemetry("outdoor-01", {"temperature_out": 26.0, "humidity_out": 55.0})

        ai_res = AIResult(
            node_id="grain-01",
            timestamp="2026-12-17T10:00:00Z",
            mold_risk_level=1,
            mold_risk_label="WARNING",
            ssl_days=22.5,
            emc=14.3,
            ah_in=19.1,
            ah_out=13.4,
            fan_recommended=True,
            reason="Test warning",
            is_simulated=False,
        )
        tf.update_ai_result(DashboardTransform.to_dict(ai_res))
        traffic = MagicMock()
        traffic.get_remaining_seconds.return_value = 120.0
        tf.sync_control_modes(traffic)
        tf.append_command_log("grain-01", "fan.set", "Bật quạt", "Web", "OK", command_id="cmd-1")

        snap = tf.build_full_snapshot()
        self.assertTrue(snap["outdoor"]["online"])
        self.assertEqual(snap["outdoor"]["temperature"], 26.0)
        self.assertEqual(len(snap["zones"]), 1)
        z = snap["zones"][0]
        self.assertEqual(z["ai"]["mold_risk_label"], "WARNING")
        self.assertEqual(z["control"]["mode"], "MANUAL")
        self.assertEqual(len(snap["command_logs"]), 1)

        self.assertTrue(tf.remove_zone("grain-01"))
        self.assertEqual(len(tf.build_full_snapshot()["zones"]), 0)


if __name__ == "__main__":
    unittest.main()
