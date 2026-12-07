import logging
import threading
from typing import Any, Iterable
from app.cloud.cloud_core_iot import CloudCoreIoT
from app.cloud.command_rpc import CommandRPC
from app.cloud.data_transform import DataTransform
from app.core.dataflow_traffic import DataflowTraffic
from app.config import TELEMETRY_TOPIC
logger = logging.getLogger(__name__)


class CoreIoT_CUC:
    """Bộ điều phối trung tâm tích hợp CoreIoT vào Dispatcher của PC Gateway."""

  

    def __init__(
        self,
        access_token: str,
        command_manager: Any,
        dataflow_traffic: DataflowTraffic,
        hostname: str = "",
        port: int = -1,
        tracked_nodes: Iterable[str] = ("grain-01", "outdoor-01"),
    ) -> None:
        self._lock = threading.Lock()
        self._node_states: dict[str, str] = {node: "OFFLINE" for node in tracked_nodes}

        self.transformer = DataTransform()
        self.cloud = CloudCoreIoT(
            access_token=access_token,
            hostname=hostname,
            port=port,
        )
        self.command_rpc = CommandRPC(
            cloud_client=self.cloud,
            transformer=self.transformer,
            command_manager=command_manager,
            dataflow_traffic=dataflow_traffic,
        )

        self.cloud.set_message_callback(self.command_rpc.send_command_rpc)

    @staticmethod
    def _to_dict(obj: Any) -> dict[str, Any]:
        if obj is None:
            return {}
        if isinstance(obj, dict):
            return obj
        if hasattr(obj, "model_dump"):
            return obj.model_dump(mode="json")
        if hasattr(obj, "dict"):
            return obj.dict()
        return vars(obj)

    def start(self) -> bool:
        return self.cloud.connect()

    def stop(self) -> None:
        self.cloud.disconnect()

    def attach_dispatcher(self, dispatcher: Any) -> None:
        """Đăng ký lắng nghe các sự kiện nội bộ trên Dispatcher."""
        dispatcher.register("telemetry_received", self.on_telemetry_received)
        dispatcher.register("ai_evaluated", self.on_ai_evaluated)
        dispatcher.register("node_status_changed", self.on_node_status_changed)
        dispatcher.register("command_ack_received", self.on_command_ack_received)

    def on_telemetry_received(self, event: dict[str, Any]) -> None:
        telemetry = event.get("telemetry")
        if telemetry is not None:
            node_id = str(getattr(telemetry, "device_id", "") or getattr(telemetry, "node_id", ""))
            payload = self._to_dict(telemetry)
        else:
            node_id = str(event.get("node_id", ""))
            payload = self._to_dict(event.get("data", event))

        if not node_id or not payload:
            return

        mapped = self.transformer.map_telemetry(node_id, payload)
        if mapped:
            self.cloud.publish(TELEMETRY_TOPIC, mapped)

    def on_ai_evaluated(self, event: dict[str, Any]) -> None:
        result = event.get("result")
        payload = self._to_dict(result) if result is not None else self._to_dict(event.get("data", event))
        if not payload:
            return

        mapped = self.transformer.map_ai_result(payload)
        if mapped:
            self.cloud.publish(TELEMETRY_TOPIC, mapped)

    def on_node_status_changed(self, event: dict[str, Any]) -> None:
        raw = self._to_dict(event.get("node", event))
        node_id = str(raw.get("node_id") or raw.get("device_id") or "")
        if not node_id:
            return

        if "status" in raw:
            status = str(raw["status"]).upper()
        elif "is_online" in raw:
            status = "ONLINE" if raw["is_online"] else "OFFLINE"
        elif "online" in raw:
            status = "ONLINE" if raw["online"] else "OFFLINE"
        else:
            status = "OFFLINE"

        with self._lock:
            self._node_states[node_id] = status
            snapshot = dict(self._node_states)

        mapped = self.transformer.map_node_status(snapshot)
        self.cloud.publish(TELEMETRY_TOPIC, mapped)

    def on_command_ack_received(self, event: dict[str, Any]) -> None:
        self.command_rpc.handle_command_ack(event)

    def process_timeouts(self, failed_commands: list[Any]) -> None:
        self.command_rpc.handle_timeout(failed_commands)