import logging
from typing import Any
from app.core.dataflow_traffic import DataflowTraffic
from app.dashboard.dashboard_command import DashboardCommand
from app.dashboard.dashboard_server import DashboardServer
from app.dashboard.dashboard_transform import DashboardTransform
from app.config import DEBUG_MODE
logger = logging.getLogger(__name__)


class Dashboard_CUC:
    """Bộ điều phối trung tâm tích hợp Local Dashboard vào Dispatcher của PC Gateway."""

    def __init__(
        self,
        command_manager: Any,
        dataflow_traffic: DataflowTraffic,
        ota_manager: Any = None,
        ai_controller: Any = None,
        health_monitor: Any = None,
        serial_client: Any = None,
        cloud_cuc: Any = None,
        database: Any = None,
        host: str = "127.0.0.1",
        port: int = 8000,
    ) -> None:
        self._health_monitor = health_monitor
        self._traffic = dataflow_traffic
        db = database if database is not None else getattr(health_monitor, "database", None)
        self.transformer = DashboardTransform()
        self.command = DashboardCommand(
            command_manager=command_manager,
            dataflow_traffic=dataflow_traffic,
            transformer=self.transformer,
            ota_manager=ota_manager,
            ai_controller=ai_controller,
            health_monitor=health_monitor,
            cloud_cuc=cloud_cuc,
            database=db,
        )
        self.server = DashboardServer(
            transformer=self.transformer,
            command_handler=self.command,
            dataflow_traffic=dataflow_traffic,
            ota_manager=ota_manager,
            serial_client=serial_client,
            cloud_cuc=cloud_cuc,
            host=host,
            port=port,
        )

        # Khởi tạo sẵn các kho đã đăng ký từ DB (hoặc từ HealthMonitor.expected_nodes)
        visibility_map: dict[str, bool] = {}
        if db is not None and hasattr(db, "list_registered_nodes"):
            for item in db.list_registered_nodes("grain"):
                visibility_map[str(item["node_id"])] = bool(item.get("is_visible", True))

        if health_monitor is not None:
            for node_id in getattr(health_monitor, "expected_nodes", []):
                nid = str(node_id)
                self.transformer.register_known_node(nid, visible=visibility_map.get(nid, True))

    def start(self) -> None:
        self.server.start()

    def stop(self) -> None:
        self.server.stop()

    def attach_dispatcher(self, dispatcher: Any) -> None:
        """Đăng ký lắng nghe các sự kiện nội bộ trên Dispatcher."""
        dispatcher.register("telemetry_received", self.on_telemetry_received)
        dispatcher.register("ai_evaluated", self.on_ai_evaluated)
        dispatcher.register("node_status_changed", self.on_node_status_changed)
        dispatcher.register("command_ack_received", self.on_command_ack_received)
        dispatcher.register("cloud_rpc_executed", self.on_cloud_rpc_executed)

    def _is_expected_node(self, node_id: str) -> bool:
        if self._health_monitor is None:
            return True
        return node_id in self._health_monitor.expected_nodes

    def on_telemetry_received(self, event: dict[str, Any]) -> None:
        telemetry = event.get("telemetry")
        if telemetry is not None:
            node_id = str(getattr(telemetry, "device_id", "") or getattr(telemetry, "node_id", ""))
            payload = self.transformer.to_dict(telemetry)
        else:
            node_id = str(event.get("node_id", ""))
            payload = self.transformer.to_dict(event.get("data", event))

        if not node_id or not payload:
            return

        if not node_id.startswith("outdoor") and not self._is_expected_node(node_id):
            return

        updated = self.transformer.update_telemetry(node_id, payload)
        self.server.broadcast_threadsafe({"event": "telemetry_updated", "data": updated})

    def on_ai_evaluated(self, event: dict[str, Any]) -> None:
        result = event.get("result")
        payload = (
            self.transformer.to_dict(result)
            if result is not None
            else self.transformer.to_dict(event.get("data", event))
        )
        node_id = str(payload.get("node_id", ""))
        if not node_id or node_id.startswith("outdoor") or not self._is_expected_node(node_id):
            return

        zone = self.transformer.update_ai_result(payload)
        if zone:
            self.server.broadcast_threadsafe({"event": "ai_updated", "data": zone})

    def on_node_status_changed(self, event: dict[str, Any]) -> None:
        raw = self.transformer.to_dict(event.get("node", event))
        node_id = str(raw.get("node_id") or raw.get("device_id") or "")
        if not node_id:
            return
        if not node_id.startswith("outdoor") and not self._is_expected_node(node_id):
            return

        if "status" in raw:
            is_online = str(raw["status"]).upper() == "ONLINE"
        elif "is_online" in raw:
            is_online = bool(raw["is_online"])
        else:
            is_online = bool(raw.get("online", False))

        updated = self.transformer.update_node_status(node_id, is_online)
        self.server.broadcast_threadsafe({"event": "node_status_updated", "data": updated})

    def on_command_ack_received(self, event: dict[str, Any]) -> None:
        raw = event.model_dump() if hasattr(event, "model_dump") else event.get("ack", event)
        if isinstance(raw, dict):
            cmd_id = str(raw.get("command_id") or raw.get("cmd_id") or "")
            status = str(raw.get("status", "ACK_OK"))
        else:
            cmd_id = str(getattr(raw, "command_id", None) or getattr(raw, "cmd_id", ""))
            status_obj = getattr(raw, "status", "ACK_OK")
            status = getattr(status_obj, "value", str(status_obj))

        updated_log = self.transformer.update_command_log_status(cmd_id, status.upper())
        if updated_log:
            self.server.broadcast_threadsafe({"event": "command_log", "data": updated_log})

    def on_cloud_rpc_executed(self, event: dict[str, Any]) -> None:
        node_id = str(event.get("node_id") or "").strip()
        method = str(event.get("method") or "").strip()
        params = event.get("params") or {}
        if not node_id:
            return
        if not node_id.startswith("outdoor") and not self._is_expected_node(node_id):
            return

        if method == "fan.set":
            enabled = bool(params.get("enabled", False))
            updated = self.transformer.update_fan_status(node_id, enabled)
            if updated:
                self.server.broadcast_threadsafe({"event": "telemetry_updated", "data": updated})
            detail = f"{'BẬT' if enabled else 'TẮT'} quạt (từ CoreIoT)"
        elif method == "mode.set":
            manual = bool(params.get("manual", False))
            dur = int(params.get("duration_s", 120 if manual else 0))
            detail = f"Chuyển sang {'MANUAL ' + str(dur) + 's' if manual else 'AUTO'} (từ CoreIoT)"
        elif method == "ota.start":
            src = str(params.get("firmware_source") or "")
            detail = f"Bắt đầu nạp OTA từ CoreIoT ({src})"
        else:
            return

        modes = self.transformer.sync_control_modes(self._traffic)
        if modes:
            self.server.broadcast_threadsafe({"event": "modes_updated", "data": modes})

        log_entry = self.transformer.append_command_log(
            node_id=node_id,
            action=method,
            detail=detail,
            source="CoreIoT",
            status="SENT",
        )
        self.server.broadcast_threadsafe({"event": "command_log", "data": log_entry})