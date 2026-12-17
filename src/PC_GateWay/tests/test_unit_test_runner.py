import logging
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.test_runner import MetricsCollector, ModeLogFilter


def _make_record(logger_name: str, msg: str) -> logging.LogRecord:
    return logging.LogRecord(
        name=logger_name,
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg=msg,
        args=(),
        exc_info=None,
    )


class TestModeLogFilter(unittest.TestCase):
    def test_rf_mode_filters_noisy_loggers(self):
        flt = ModeLogFilter("rf", node_filter="grain-01")
        self.assertTrue(flt.filter(_make_record("app.core.pipeline", "node=grain-01 seq=1")))
        self.assertFalse(flt.filter(_make_record("app.core.pipeline", "node=outdoor-01 seq=1")))
        self.assertFalse(flt.filter(_make_record("uvicorn.access", "GET /api/state")))
        self.assertFalse(flt.filter(_make_record("app.cloud.core_iot_cuc", "MQTT ping")))
        self.assertFalse(flt.filter(_make_record("app.ai.controller", "AI eval")))
        self.assertTrue(flt.filter(_make_record("test_runner", "[RF] summary")))

    def test_ai_mode_allows_ai_and_blocks_dashboard(self):
        flt = ModeLogFilter("ai")
        self.assertTrue(flt.filter(_make_record("app.ai.controller", "risk=SAFE")))
        self.assertFalse(flt.filter(_make_record("app.dashboard.dashboard_server", "WS client")))


class TestMetricsCollector(unittest.TestCase):
    def test_rf_pdr_calculation(self):
        c = MetricsCollector("rf", node_filter="grain-01")
        c.record_rf_packet("grain-01", 1, now=1.0)
        dt, lost = c.record_rf_packet("grain-01", 3, now=3.0)
        c.record_rf_duplicate()
        self.assertAlmostEqual(dt, 2.0, places=3)
        self.assertEqual(lost, 1)
        summary = c.build_summary()
        self.assertIn("66.67%", summary)
        self.assertIn("Gói trùng lặp (duplicate) : 1", summary)

    def test_cmd_rtt_and_ack_rate(self):
        c = MetricsCollector("cmd")
        c.record_cmd_sent("cmd-1", now=10.0)
        rtt = c.record_cmd_ack("cmd-1", now=10.05)
        self.assertAlmostEqual(rtt, 50.0, places=2)
        c.record_cmd_sent("cmd-2", now=11.0)
        c.record_cmd_failed(1)
        summary = c.build_summary()
        self.assertIn("50.00%", summary)
        self.assertIn("50.00 / 50.00 / 50.00", summary)


if __name__ == "__main__":
    unittest.main()
