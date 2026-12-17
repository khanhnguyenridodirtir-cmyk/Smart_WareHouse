import sys
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.cloud.core_iot_cuc import CoreIoT_CUC
from app.cloud.data_transform import DataTransform
from app.config import GATEWAY_CONNECT_TOPIC, GATEWAY_RPC_TOPIC, TELEMETRY_TOPIC
from app.core.dataflow_traffic import DataflowTraffic


class TestCoreIoTGateway(unittest.TestCase):
    def test_connect_payload_and_telemetry_format(self):
        tf = DataTransform()
        self.assertEqual(
            tf.build_connect_payload("grain-02"),
            {"device": "grain-02", "type": "Grain Node"},
        )
        self.assertEqual(
            tf.build_connect_payload("outdoor-01"),
            {"device": "outdoor-01", "type": "Outdoor Station"},
        )

        grain_payload = tf.map_telemetry(
            "grain-02",
            {
                "temperature": 28.5,
                "temperature_object": 30.1,
                "humidity": 65.2,
                "air_quality": 412.6,
                "fan_status": "ON",
            },
            extra_values={"node_status": "ONLINE", "control_mode": "AUTO"},
            ts_ms=1700000000000,
        )
        self.assertEqual(
            grain_payload,
            {
                "grain-02": [
                    {
                        "ts": 1700000000000,
                        "values": {
                            "air_temperature_c": 28.5,
                            "grain_temperature_c": 30.1,
                            "air_humidity_pct": 65.2,
                            "air_quality_ppm": 412.6,
                            "fan_status": True,
                            "node_status": "ONLINE",
                            "control_mode": "AUTO",
                        },
                    }
                ]
            },
        )

        outdoor_payload = tf.map_telemetry(
            "outdoor-01",
            {"temperature_out": 31.2, "humidity_out": 70.0},
            ts_ms=1700000000000,
        )
        self.assertEqual(
            outdoor_payload,
            {
                "outdoor-01": [
                    {
                        "ts": 1700000000000,
                        "values": {
                            "outdoor_temperature_c": 31.2,
                            "outdoor_humidity_pct": 70.0,
                        },
                    }
                ]
            },
        )

    def test_outdoor_node_status_sync_to_coreiot(self):
        cmd_mgr = MagicMock()
        traffic = DataflowTraffic(default_manual_hold_s=120)
        cuc = CoreIoT_CUC(
            access_token="dummy-token",
            command_manager=cmd_mgr,
            dataflow_traffic=traffic,
        )
        cuc.cloud = MagicMock()
        cuc.cloud.is_connected.return_value = True
        cuc.cloud.publish.return_value = True

        cuc.on_node_status_changed({"node_id": "outdoor-01", "status": "OFFLINE"})
        sent = [
            call.args[1]
            for call in cuc.cloud.publish.call_args_list
            if call.args[0] == TELEMETRY_TOPIC
        ]
        self.assertTrue(
            any(p.get("outdoor-01", [{}])[0].get("values") == {"node_status": "OFFLINE"} for p in sent)
        )

    def test_ai_result_mapping_levels(self):
        tf = DataTransform()
        self.assertEqual(
            tf.map_ai_result({"node_id": "grain-01", "mold_risk_level": 0}),
            ("grain-01", {"mold_risk": "LOW"}),
        )
        self.assertEqual(
            tf.map_ai_result({"node_id": "grain-01", "mold_risk_level": 1}),
            ("grain-01", {"mold_risk": "MEDIUM"}),
        )
        self.assertEqual(
            tf.map_ai_result({"node_id": "grain-02", "mold_risk_level": 2}),
            ("grain-02", {"mold_risk": "HIGH"}),
        )

    def test_cuc_auto_connect_and_rpc_flow(self):
        cmd_mgr = MagicMock()
        cmd_mgr.send_command.return_value = {"command_id": "cmd-123"}
        traffic = DataflowTraffic(default_manual_hold_s=120)

        cuc = CoreIoT_CUC(
            access_token="dummy-token",
            command_manager=cmd_mgr,
            dataflow_traffic=traffic,
        )
        cuc.cloud = MagicMock()
        cuc.cloud.is_connected.return_value = True
        cuc.cloud.publish.return_value = True
        cuc.command_rpc._cloud = cuc.cloud

        # 1. Telemetry from grain-02 triggers auto-connect + gateway telemetry
        cuc.on_telemetry_received(
            {
                "node_id": "grain-02",
                "data": {
                    "temperature": 27.0,
                    "temperature_object": 28.0,
                    "humidity": 60.0,
                    "fan_status": False,
                },
            }
        )
        topics_sent = [call.args[0] for call in cuc.cloud.publish.call_args_list]
        self.assertIn(GATEWAY_CONNECT_TOPIC, topics_sent)
        self.assertIn(TELEMETRY_TOPIC, topics_sent)

        # 2. mode.set MANUAL 25m (1500s) -> locks AI & replies ACK on v1/gateway/rpc
        cuc.cloud.publish.reset_mock()
        cuc.command_rpc.send_command_rpc(
            GATEWAY_RPC_TOPIC,
            {
                "device": "grain-02",
                "data": {"id": 42, "method": "mode.set", "params": {"manual": True, "duration_s": 1500}},
            },
        )
        self.assertEqual(cuc.get_control_mode("grain-02"), "MANUAL")
        self.assertFalse(traffic.can_ai_control("grain-02"))
        cuc.cloud.publish.assert_any_call(
            GATEWAY_RPC_TOPIC,
            {"device": "grain-02", "id": 42, "data": {"ok": True}},
        )

        # 3. fan.set without duration_s -> preserves existing 1500s MANUAL timer
        cuc.cloud.publish.reset_mock()
        cuc.command_rpc.send_command_rpc(
            GATEWAY_RPC_TOPIC,
            {
                "device": "grain-02",
                "data": {"id": 43, "method": "fan.set", "params": {"enabled": True}},
            },
        )
        cmd_mgr.send_command.assert_called_once()
        self.assertEqual(cmd_mgr.send_command.call_args.kwargs["target_node_id"], "grain-02")
        self.assertGreaterEqual(cuc.get_manual_remaining_seconds("grain-02"), 1495)
        cuc.cloud.publish.assert_any_call(
            GATEWAY_RPC_TOPIC,
            {"device": "grain-02", "id": 43, "data": {"ok": True}},
        )

        # 4. Simulate manual timer expiration -> reverts to AUTO
        cuc.cloud.publish.reset_mock()
        cuc._manual_until["grain-02"] = time.time() - 1.0
        cuc.process_manual_timers()
        self.assertEqual(cuc.get_control_mode("grain-02"), "AUTO")
        self.assertTrue(traffic.can_ai_control("grain-02"))
        published_auto = [
            call.args[1]
            for call in cuc.cloud.publish.call_args_list
            if call.args[0] == TELEMETRY_TOPIC
        ]
        self.assertTrue(
            any(
                p["grain-02"][0]["values"].get("control_mode") == "AUTO"
                and p["grain-02"][0]["values"].get("manual_remaining_s") == 0
                for p in published_auto
            )
        )

    def test_local_dashboard_syncs_to_coreiot(self):
        import importlib.util
        import types

        if "app.dashboard" not in sys.modules:
            pkg = types.ModuleType("app.dashboard")
            pkg.__path__ = [str(Path(__file__).resolve().parents[1] / "app" / "dashboard")]
            sys.modules["app.dashboard"] = pkg

        dash_dir = Path(__file__).resolve().parents[1] / "app" / "dashboard"
        spec_tf = importlib.util.spec_from_file_location(
            "app.dashboard.dashboard_transform", dash_dir / "dashboard_transform.py"
        )
        mod_tf = importlib.util.module_from_spec(spec_tf)
        sys.modules["app.dashboard.dashboard_transform"] = mod_tf
        spec_tf.loader.exec_module(mod_tf)

        spec_cmd = importlib.util.spec_from_file_location(
            "app.dashboard.dashboard_command", dash_dir / "dashboard_command.py"
        )
        mod_cmd = importlib.util.module_from_spec(spec_cmd)
        sys.modules["app.dashboard.dashboard_command"] = mod_cmd
        spec_cmd.loader.exec_module(mod_cmd)

        cmd_mgr = MagicMock()
        cmd_mgr.send_command.return_value = {"command_id": "cmd-local-1"}
        traffic = DataflowTraffic(default_manual_hold_s=120)

        cuc = CoreIoT_CUC(
            access_token="dummy-token",
            command_manager=cmd_mgr,
            dataflow_traffic=traffic,
        )
        cuc.cloud = MagicMock()
        cuc.cloud.is_connected.return_value = True
        cuc.cloud.publish.return_value = True

        dash_cmd = mod_cmd.DashboardCommand(
            command_manager=cmd_mgr,
            dataflow_traffic=traffic,
            transformer=mod_tf.DashboardTransform(),
            cloud_cuc=cuc,
        )

        res = dash_cmd.control_fan("grain-01", enabled=True, duration_s=300)
        self.assertTrue(res["ok"])
        self.assertEqual(cuc.get_control_mode("grain-01"), "MANUAL")
        published_manual = [
            call.args[1]
            for call in cuc.cloud.publish.call_args_list
            if call.args[0] == TELEMETRY_TOPIC
        ]
        self.assertTrue(
            any(
                p["grain-01"][0]["values"]
                == {"control_mode": "MANUAL", "manual_remaining_s": 300, "fan_status": True}
                for p in published_manual
            )
        )

        cuc.cloud.publish.reset_mock()
        res_auto = dash_cmd.release_manual_override("grain-01")
        self.assertTrue(res_auto["ok"])
        self.assertEqual(cuc.get_control_mode("grain-01"), "AUTO")
        published_auto = [
            call.args[1]
            for call in cuc.cloud.publish.call_args_list
            if call.args[0] == TELEMETRY_TOPIC
        ]
        self.assertTrue(
            any(
                p["grain-01"][0]["values"] == {"control_mode": "AUTO", "manual_remaining_s": 0}
                for p in published_auto
            )
        )

    def test_ota_start_rpc_from_coreiot(self):
        cmd_mgr = MagicMock()
        traffic = DataflowTraffic(default_manual_hold_s=120)
        ota_mgr = MagicMock()
        ota_mgr.is_busy = False
        ota_mgr.start_ota.return_value = True

        cuc = CoreIoT_CUC(
            access_token="dummy-token",
            command_manager=cmd_mgr,
            dataflow_traffic=traffic,
            ota_manager=ota_mgr,
        )
        cuc.cloud = MagicMock()
        cuc.cloud.is_connected.return_value = True
        cuc.cloud.publish.return_value = True
        cuc.command_rpc._cloud = cuc.cloud

        cuc.command_rpc.send_command_rpc(
            GATEWAY_RPC_TOPIC,
            {
                "device": "grain-01",
                "data": {
                    "id": 99,
                    "method": "ota.start",
                    "params": {"url": "data/firmware/grain_v2.bin"},
                },
            },
        )
        ota_mgr.start_ota.assert_called_once_with("grain-01", "data/firmware/grain_v2.bin")
        cuc.cloud.publish.assert_any_call(
            GATEWAY_RPC_TOPIC,
            {"device": "grain-01", "id": 99, "data": {"ok": True}},
        )

        # Case 2: OTA for outdoor-01 triggered from Selected Grain Node (grain-01)
        ota_mgr.start_ota.reset_mock()
        cuc.cloud.publish.reset_mock()
        cuc.command_rpc.send_command_rpc(
            GATEWAY_RPC_TOPIC,
            {
                "device": "grain-01",
                "data": {
                    "id": 100,
                    "method": "ota.start",
                    "params": {"node_id": "outdoor-01", "firmware_source": "data/firmware/firmware.bin"},
                },
            },
        )
        ota_mgr.start_ota.assert_called_once_with("outdoor-01", "data/firmware/firmware.bin")
        cuc.cloud.publish.assert_any_call(
            GATEWAY_RPC_TOPIC,
            {"device": "grain-01", "id": 100, "data": {"ok": True}},
        )

    def test_ota_progress_telemetry_sync(self):
        cmd_mgr = MagicMock()
        traffic = DataflowTraffic(default_manual_hold_s=120)
        ota_mgr = MagicMock()

        cuc = CoreIoT_CUC(
            access_token="dummy-token",
            command_manager=cmd_mgr,
            dataflow_traffic=traffic,
            ota_manager=ota_mgr,
        )
        cuc.cloud = MagicMock()
        cuc.cloud.is_connected.return_value = True
        cuc.cloud.publish.return_value = True

        # 1. Sending chunks (5/10 -> 50.0%)
        ota_mgr.is_busy = True
        ota_mgr.state = "sending_chunks"
        ota_mgr.target_node_id = "grain-01"
        ota_mgr.total_chunks = 10
        ota_mgr.current_chunk_idx = 4
        ota_mgr.active_command_id = "cmd-ota-5"
        cuc.sync_ota_progress()

        sent_mid = [
            call.args[1]
            for call in cuc.cloud.publish.call_args_list
            if call.args[0] == TELEMETRY_TOPIC
        ]
        self.assertTrue(
            any(
                p["grain-01"][0]["values"] == {
                    "ota_progress": 50.0,
                    "ota_state": "UPDATING",
                    "ota_chunk": "5/10",
                }
                for p in sent_mid
            )
        )

        # 2. Sending end -> Idle (COMPLETED 100%)
        cuc.cloud.publish.reset_mock()
        ota_mgr.state = "sending_end"
        ota_mgr.current_chunk_idx = 10
        ota_mgr.active_command_id = "cmd-ota-end"
        cuc.sync_ota_progress()

        ota_mgr.is_busy = False
        ota_mgr.state = "idle"
        ota_mgr.target_node_id = None
        cuc.sync_ota_progress()

        sent_done = [
            call.args[1]
            for call in cuc.cloud.publish.call_args_list
            if call.args[0] == TELEMETRY_TOPIC
        ]
        self.assertTrue(
            any(
                p["grain-01"][0]["values"] == {
                    "ota_progress": 100.0,
                    "ota_state": "COMPLETED",
                    "ota_chunk": "10/10",
                }
                for p in sent_done
            )
        )


if __name__ == "__main__":
    unittest.main()
