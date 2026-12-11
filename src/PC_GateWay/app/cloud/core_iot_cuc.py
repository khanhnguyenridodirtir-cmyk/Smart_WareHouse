import logging
import threading
import time
from typing import Any, Iterable
from app.cloud.cloud_core_iot import CloudCoreIoT
from app.cloud.command_rpc import CommandRPC
from app.cloud.data_transform import DataTransform
from app.config import GATEWAY_CONNECT_TOPIC, TELEMETRY_TOPIC
from app.core.dataflow_traffic import DataflowTraffic

logger = logging.getLogger(__name__)


class CoreIoT_CUC:
    """Bộ điều phối trung tâm tích hợp CoreIoT Gateway API vào Dispatcher của PC Gateway."""

    def __init__(
        self,
        access_token: str,
        command_manager: Any,
        dataflow_traffic: DataflowTraffic,
        hostname: str = "",
        port: int = -1,
        tracked_nodes: Iterable[str] = ("grain-01", "outdoor-01"),
        ota_manager: Any = None,
        ai_controller: Any = None,
    ) -> None:
        self._lock = threading.Lock()
        self._node_states: dict[str, str] = {node: "OFFLINE" for node in tracked_nodes}
        self._declared_devices: set[str] = set()
        self._control_modes: dict[str, str] = {}
        self._manual_until: dict[str, float] = {}
        self._latest_grain_values: dict[str, dict[str, Any]] = {}
        self._traffic = dataflow_traffic
        self._ota_manager = ota_manager
        self._ai_controller = ai_controller
        self._dispatcher: Any = None
        self._last_ota_node: str = ""
        self._last_ota_mirror_node: str = ""
        self._last_ota_state: str = "idle"
        self._last_ota_cmd_id: str = ""
        self._last_ota_total: int = 0
        self._last_ota_sent_pct: float = -1.0
        self._last_ota_sent_at: float = 0.0

        self.transformer = DataTransform()
        self.cloud = CloudCoreIoT(
            access_token=access_token,
            hostname=hostname or "app.coreiot.io",
            port=port if port > 0 else 1883,
            on_connect_callback=self.on_cloud_connected,
        )
        self.command_rpc = CommandRPC(
            cloud_client=self.cloud,
            transformer=self.transformer,
            command_manager=command_manager,
            dataflow_traffic=dataflow_traffic,
            ota_manager=ota_manager,
            on_mode_changed=self._set_node_mode,
            on_device_ensure=self.ensure_device_connected,
            get_control_mode=self.get_control_mode,
            on_rpc_executed=self._notify_rpc_executed,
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

    def on_cloud_connected(self) -> None:
        """Reset danh sách thiết bị con đã khai báo mỗi khi kết nối lại phiên MQTT mới."""
        with self._lock:
            self._declared_devices.clear()
            known_nodes = list(self._node_states.keys())

        for node_id in known_nodes:
            self.ensure_device_connected(node_id)

    def ensure_device_connected(self, node_id: str) -> None:
        """Khai báo thiết bị con lần đầu lên v1/gateway/connect nếu chưa khai báo trong phiên."""
        if not node_id or not self.cloud.is_connected():
            return

        with self._lock:
            if node_id in self._declared_devices:
                return

        connect_payload = self.transformer.build_connect_payload(node_id)
        if self.cloud.publish(GATEWAY_CONNECT_TOPIC, connect_payload):
            with self._lock:
                self._declared_devices.add(node_id)
            logger.info("[CoreIoT_CUC] Đã khai báo thiết bị con: %s", connect_payload)

    def _set_node_mode(self, node_id: str, mode: str, manual_until: float) -> None:
        with self._lock:
            self._control_modes[node_id] = mode
            if mode == "MANUAL" and manual_until > 0:
                self._manual_until[node_id] = manual_until
                rem_s = max(0, int(round(manual_until - time.time())))
            else:
                self._manual_until.pop(node_id, None)
                rem_s = 0
            if node_id in self._latest_grain_values:
                self._latest_grain_values[node_id]["control_mode"] = mode
                self._latest_grain_values[node_id]["manual_remaining_s"] = rem_s

    def get_control_mode(self, node_id: str) -> str:
        with self._lock:
            return self._control_modes.get(node_id, "AUTO")

    def get_manual_remaining_seconds(self, node_id: str) -> int:
        with self._lock:
            if self._control_modes.get(node_id) != "MANUAL":
                return 0
            until = self._manual_until.get(node_id, 0.0)
            return max(0, int(round(until - time.time())))

    def sync_local_control(
        self,
        node_id: str,
        control_mode: str,
        duration_s: int = 0,
        fan_status: bool | None = None,
    ) -> None:
        """Đồng bộ ngay thao tác từ Local Dashboard (bật/tắt quạt, trả về AUTO) lên CoreIoT."""
        if not node_id or not node_id.startswith("grain"):
            return

        mode = str(control_mode).strip().upper()
        if mode == "MANUAL":
            hold_s = duration_s if duration_s > 0 else 120
            manual_until = time.time() + hold_s
            remaining_s = int(hold_s)
        else:
            mode = "AUTO"
            manual_until = 0.0
            remaining_s = 0

        self._set_node_mode(node_id, mode, manual_until)
        self.ensure_device_connected(node_id)

        values: dict[str, Any] = {
            "control_mode": mode,
            "manual_remaining_s": remaining_s,
        }
        if fan_status is not None:
            values["fan_status"] = bool(fan_status)

        mapped = self.transformer.wrap_gateway_telemetry(node_id, values)
        self.cloud.publish(TELEMETRY_TOPIC, mapped)

    def _notify_rpc_executed(self, node_id: str, method: str, params: dict[str, Any]) -> None:
        if method == "ota.start":
            src_node = str(params.get("rpc_source_node") or "").strip()
            self._last_ota_mirror_node = src_node if (src_node and src_node != node_id) else ""
        if self._dispatcher is not None:
            self._dispatcher.dispatch(
                "cloud_rpc_executed",
                {"node_id": node_id, "method": method, "params": params},
            )

    def attach_dispatcher(self, dispatcher: Any) -> None:
        """Đăng ký lắng nghe các sự kiện nội bộ trên Dispatcher."""
        self._dispatcher = dispatcher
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

        if (
            node_id.startswith("grain")
            and self._ai_controller is not None
            and hasattr(self._ai_controller, "cache")
            and self._ai_controller.cache.is_simulated(node_id)
        ):
            sim_state = self._ai_controller.cache.get_grain_state(node_id)
            if sim_state:
                payload = {**payload, **sim_state}

        self.ensure_device_connected(node_id)

        extra_values: dict[str, Any] = {}
        with self._lock:
            self._node_states[node_id] = "ONLINE"
            if node_id.startswith("grain"):
                mode = self._control_modes.get(node_id, "AUTO")
                until = self._manual_until.get(node_id, 0.0)
                rem_s = max(0, int(round(until - time.time()))) if mode == "MANUAL" else 0
                extra_values["node_status"] = "ONLINE"
                extra_values["control_mode"] = mode
                extra_values["manual_remaining_s"] = rem_s
            elif node_id.startswith("outdoor"):
                extra_values["node_status"] = "ONLINE"

        values = self.transformer.map_telemetry_values(node_id, payload)
        values.update(extra_values)
        if not values:
            return

        if node_id.startswith("grain"):
            with self._lock:
                merged = self._latest_grain_values.setdefault(node_id, {})
                merged.update(values)
                values = dict(merged)

        mapped = self.transformer.wrap_gateway_telemetry(node_id, values)
        self.cloud.publish(TELEMETRY_TOPIC, mapped)

    def on_ai_evaluated(self, event: dict[str, Any]) -> None:
        result = event.get("result")
        payload = self._to_dict(result) if result is not None else self._to_dict(event.get("data", event))
        if not payload:
            return

        node_id, ai_values = self.transformer.map_ai_result(payload)
        if not node_id or not ai_values:
            return

        self.ensure_device_connected(node_id)
        if node_id.startswith("grain"):
            with self._lock:
                merged = self._latest_grain_values.setdefault(node_id, {})
                merged.update(ai_values)
                out_values = dict(merged)
        else:
            out_values = ai_values
        mapped = self.transformer.wrap_gateway_telemetry(node_id, out_values)
        self.cloud.publish(TELEMETRY_TOPIC, mapped)

    def on_node_status_changed(self, event: dict[str, Any]) -> None:
        raw = self._to_dict(event.get("node", event))
        node_id = str(raw.get("node_id") or raw.get("device_id") or "").strip()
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

        if node_id.startswith(("grain", "outdoor")):
            self.ensure_device_connected(node_id)
            values = self.transformer.map_node_status(status)
            if node_id.startswith("grain"):
                with self._lock:
                    merged = self._latest_grain_values.setdefault(node_id, {})
                    merged.update(values)
                    out_values = dict(merged)
            else:
                out_values = values
            mapped = self.transformer.wrap_gateway_telemetry(node_id, out_values)
            self.cloud.publish(TELEMETRY_TOPIC, mapped)

    def on_command_ack_received(self, event: dict[str, Any]) -> None:
        self.command_rpc.handle_command_ack(event)
        self.sync_ota_progress()

    def sync_ota_progress(self, failed_commands: list[Any] | None = None) -> None:
        """Đẩy tiến độ nạp OTA (ota_progress, ota_state, ota_chunk) lên CoreIoT theo node."""
        if self._ota_manager is None:
            return

        state_raw = getattr(self._ota_manager, "state", "idle")
        state_val = str(getattr(state_raw, "value", state_raw)).lower()
        is_busy = bool(getattr(self._ota_manager, "is_busy", False))
        target_node = str(getattr(self._ota_manager, "target_node_id", "") or "")
        total = int(getattr(self._ota_manager, "total_chunks", 0) or 0)
        idx = int(getattr(self._ota_manager, "current_chunk_idx", 0) or 0)
        active_cmd_id = str(getattr(self._ota_manager, "active_command_id", "") or "")

        failed_ids = {
            str(
                c.get("command_id", "")
                if isinstance(c, dict)
                else getattr(c, "command_id", "")
            )
            for c in (failed_commands or [])
        }

        if is_busy and target_node:
            if state_val == "sending_begin":
                pct = 0.0
                ota_state = "STARTING"
                chunk_label = f"0/{total}"
            elif state_val == "sending_end":
                pct = 100.0
                ota_state = "UPDATING"
                chunk_label = f"{total}/{total}"
            else:
                current = min(total, idx + 1) if total > 0 else 0
                pct = round((current / total) * 100.0, 1) if total > 0 else 0.0
                ota_state = "UPDATING"
                chunk_label = f"{current}/{total}"

            now = time.monotonic()
            state_changed = state_val != self._last_ota_state or target_node != self._last_ota_node
            pct_changed = pct != self._last_ota_sent_pct
            pct_jumped = abs(pct - self._last_ota_sent_pct) >= 5.0
            time_elapsed = (now - self._last_ota_sent_at) >= 1.0

            self._last_ota_node = target_node
            self._last_ota_state = state_val
            self._last_ota_cmd_id = active_cmd_id
            self._last_ota_total = total

            if state_changed or (pct_changed and (pct_jumped or time_elapsed)):
                self._last_ota_sent_pct = pct
                self._last_ota_sent_at = now
                ota_values = {
                    "ota_progress": pct,
                    "ota_state": ota_state,
                    "ota_chunk": chunk_label,
                }
                targets = [target_node]
                mirror = self._last_ota_mirror_node
                if not mirror and target_node.startswith("outdoor"):
                    with self._lock:
                        mirror = next((n for n in self._node_states if n.startswith("grain")), "")
                if mirror and mirror != target_node:
                    targets.append(mirror)
                for dev in targets:
                    self.ensure_device_connected(dev)
                    mapped = self.transformer.wrap_gateway_telemetry(dev, ota_values)
                    self.cloud.publish(TELEMETRY_TOPIC, mapped)
            return

        # Chuyển từ đang bận -> idle (hoàn tất hoặc thất bại)
        if self._last_ota_state != "idle" and self._last_ota_node:
            finished_node = self._last_ota_node
            mirror_node = self._last_ota_mirror_node
            prev_state = self._last_ota_state
            prev_cmd_id = self._last_ota_cmd_id
            prev_total = self._last_ota_total

            self._last_ota_node = ""
            self._last_ota_mirror_node = ""
            self._last_ota_state = "idle"
            self._last_ota_cmd_id = ""
            self._last_ota_total = 0
            self._last_ota_sent_pct = -1.0

            succeeded = (prev_state == "sending_end") and (prev_cmd_id not in failed_ids)
            final_state = "COMPLETED" if succeeded else "FAILED"
            final_pct = 100.0 if succeeded else 0.0
            final_chunk = f"{prev_total}/{prev_total}" if succeeded else "0/0"

            final_values = {
                "ota_progress": final_pct,
                "ota_state": final_state,
                "ota_chunk": final_chunk,
            }
            targets = [finished_node]
            if not mirror_node and finished_node.startswith("outdoor"):
                with self._lock:
                    mirror_node = next((n for n in self._node_states if n.startswith("grain")), "")
            if mirror_node and mirror_node != finished_node:
                targets.append(mirror_node)
            for dev in targets:
                self.ensure_device_connected(dev)
                mapped = self.transformer.wrap_gateway_telemetry(dev, final_values)
                self.cloud.publish(TELEMETRY_TOPIC, mapped)

    def process_manual_timers(self) -> None:
        """Kiểm tra hết hạn Manual để tự động trả quyền về AUTO và đồng bộ lên CoreIoT."""
        now = time.time()
        expired_nodes: list[str] = []

        with self._lock:
            for node_id, until in list(self._manual_until.items()):
                if self._control_modes.get(node_id) == "MANUAL" and now >= until:
                    self._control_modes[node_id] = "AUTO"
                    del self._manual_until[node_id]
                    expired_nodes.append(node_id)

        for node_id in expired_nodes:
            self._traffic.clear_manual_override(node_id)
            self.ensure_device_connected(node_id)
            mapped = self.transformer.wrap_gateway_telemetry(
                node_id, {"control_mode": "AUTO", "manual_remaining_s": 0}
            )
            self.cloud.publish(TELEMETRY_TOPIC, mapped)
            logger.info("[CoreIoT_CUC] Hết thời gian MANUAL của %s -> Tự động chuyển về AUTO", node_id)

    def process_timeouts(self, failed_commands: list[Any]) -> None:
        self.command_rpc.handle_timeout(failed_commands)
        self.process_manual_timers()
        self.sync_ota_progress(failed_commands)
