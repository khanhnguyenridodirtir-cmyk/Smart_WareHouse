import logging
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import CommandManager, Dispatcher
from app.models import CommandAck, ResponseStatus
from scripts.test_runner import MetricsCollector, ModeLogFilter, attach_measurement_wrappers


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

    def test_cmd_wrapper_captures_ack_via_dispatcher_and_filters_node(self):
        dispatcher = Dispatcher()
        serial = MagicMock()
        serial.send.return_value = True
        cmd_mgr = CommandManager(serial_client=serial)
        dispatcher.register("command_ack_received", cmd_mgr.handle_ack)

        pipeline = SimpleNamespace(dispatcher=dispatcher)
        collector = MetricsCollector("cmd", node_filter="grain-01")
        attach_measurement_wrappers(
            mode="cmd",
            collector=collector,
            runner_logger=logging.getLogger("test_runner"),
            pipeline=pipeline,
            command_manager=cmd_mgr,
            ota_manager=MagicMock(),
            ai_controller=MagicMock(),
        )

        # Lệnh tới gw-01 (alert.set) phải bị bỏ qua khi --node grain-01
        cmd_mgr.send_command("gw-01", "alert.set", {"level": "safe"})
        cmd = cmd_mgr.send_command("grain-01", "fan.set", {"enabled": False})
        self.assertIsNotNone(cmd)

        ack = CommandAck(
            command_id=cmd.command_id,
            target_node_id="grain-01",
            status=ResponseStatus.ACKNOWLEDGED,
            timestamp=datetime.now(timezone.utc),
        )
        dispatcher.dispatch("command_ack_received", ack)

        self.assertEqual(collector.cmd_sent, 1)
        self.assertEqual(collector.cmd_acked, 1)
        self.assertEqual(len(collector.cmd_rtts_ms), 1)

    def test_health_detailed_summary(self):
        c = MetricsCollector("health")
        c.record_cloud_disconnect(now=100.0)
        c.record_health_telemetry(cloud_connected=False)
        c.record_health_telemetry(cloud_connected=False)
        downtime = c.record_cloud_reconnect(now=145.5)
        c.record_health_change(False, node_id="grain-01")
        c.record_health_change(True, node_id="grain-01")

        self.assertAlmostEqual(downtime, 45.5, places=2)
        summary = c.build_summary()
        self.assertIn("Lưu đệm SQLite khi offline: 2", summary)
        self.assertIn("Số lần mất kết nối Cloud  : 1", summary)
        self.assertIn("45.50 s", summary)
        self.assertIn("NODE grain-01 -> OFFLINE", summary)

    def test_e2e_and_multi_ota_summaries(self):
        c_e2e = MetricsCollector("e2e")
        c_e2e.record_e2e_tel_pub(1, now=10.0)
        lat = c_e2e.record_e2e_tel_puback(1, now=10.25)
        self.assertAlmostEqual(lat, 250.0, places=2)
        c_e2e.record_e2e_rpc_cmd("cmd-1", t_rpc_rx=20.0, t_cmd_tx=20.01)
        e2e_ms, local_ms = c_e2e.record_e2e_rpc_ack("cmd-1", now=20.06)
        self.assertAlmostEqual(e2e_ms, 60.0, places=2)
        self.assertAlmostEqual(local_ms, 50.0, places=2)
        s_e2e = c_e2e.build_summary()
        self.assertIn("250.00 / 250.00 / 250.00 ms", s_e2e)
        self.assertIn("Rate: 100.00%", s_e2e)

        c_ota = MetricsCollector("ota")
        c_ota.record_ota_start("grain-01", "fw.bin", 1000, 10, "abcdef123456", now=100.0)
        c_ota.record_ota_finish("completed", now=150.0)
        c_ota.record_ota_start("grain-01", "fw.bin", 1000, 10, "abcdef123456", now=200.0)
        c_ota.record_ota_finish("completed", now=260.0)
        s_ota = c_ota.build_summary()
        self.assertIn("Số lần nạp OTA hoàn tất   : 2", s_ota)
        self.assertIn("55.00 / 50.00 / 60.00 s", s_ota)


if __name__ == "__main__":
    unittest.main()
