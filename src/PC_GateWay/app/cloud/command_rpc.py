import base64
import logging
from pathlib import Path
import re
import threading
import time
from typing import Any, Callable, Optional
from app.cloud.cloud_core_iot import CloudCoreIoT
from app.cloud.data_transform import DataTransform
from app.core.dataflow_traffic import DataflowTraffic

logger = logging.getLogger(__name__)


class CommandRPC:
    """Quản lý vòng đời khép kín của các lệnh RPC từ CoreIoT xuống phần cứng."""

    def __init__(
        self,
        cloud_client: CloudCoreIoT,
        transformer: DataTransform,
        command_manager: Any,
        dataflow_traffic: DataflowTraffic,
        ota_manager: Any = None,
        on_mode_changed: Optional[Callable[[str, str, float], None]] = None,
        on_device_ensure: Optional[Callable[[str], None]] = None,
        get_control_mode: Optional[Callable[[str], str]] = None,
        on_rpc_executed: Optional[Callable[[str, str, dict[str, Any]], None]] = None,
    ) -> None:
        self._cloud = cloud_client
        self._transformer = transformer
        self._command_manager = command_manager
        self._traffic = dataflow_traffic
        self._ota_manager = ota_manager
        self._on_mode_changed = on_mode_changed
        self._on_device_ensure = on_device_ensure
        self._get_control_mode = get_control_mode
        self._on_rpc_executed = on_rpc_executed

        self._lock = threading.Lock()
        self._pending_rpcs: dict[str, dict[str, Any]] = {}
        self._handlers: dict[str, Callable[[dict[str, Any]], None]] = {
            "fan.set": self._execute_fan_set,
            "mode.set": self._execute_mode_set,
            "ota.start": self._execute_ota_start,
        }

    @staticmethod
    def _extract_cmd_id(obj: Any) -> str:
        if obj is None:
            return ""
        if isinstance(obj, dict):
            return str(obj.get("command_id") or obj.get("cmd_id") or obj.get("id") or "")
        return str(
            getattr(obj, "command_id", None)
            or getattr(obj, "cmd_id", None)
            or getattr(obj, "id", None)
            or ""
        )

    def _publish_rpc_ack(
        self,
        parsed: dict[str, Any],
        success: bool,
        error: str = "",
        extra_values: Optional[dict[str, Any]] = None,
    ) -> None:
        node_id = str(parsed.get("node_id") or "").strip()
        if node_id and self._on_device_ensure:
            self._on_device_ensure(node_id)

        packets = self._transformer.build_rpc_ack_packets(
            request_id=parsed["request_id"],
            parsed_cmd=parsed,
            success=success,
            error=error,
            extra_values=extra_values,
        )
        for out_topic, out_payload in packets:
            self._cloud.publish(out_topic, out_payload)

    def send_command_rpc(self, topic: str, raw_payload: dict[str, Any]) -> None:
        """Đón gói RPC thô từ CloudCoreIoT, biên dịch và định tuyến thực thi."""
        parsed = self._transformer.parse_rpc_command(topic, raw_payload)
        if not parsed:
            logger.warning("[CommandRPC] Bỏ qua gói RPC không hỗ trợ: topic=%s, payload=%s", topic, raw_payload)
            return

        handler = self._handlers.get(parsed["method"])
        if not handler:
            logger.warning("[CommandRPC] Method chưa hỗ trợ: %r (parsed=%s)", parsed["method"], parsed)
            self._publish_rpc_ack(parsed, success=False, error="Unsupported method")
            return

        handler(parsed)

    def _execute_fan_set(self, parsed: dict[str, Any]) -> None:
        node_id = parsed["node_id"]
        params = parsed["params"]
        request_id = parsed["request_id"]
        duration_s = int(params.get("duration_s", 0))
        has_duration = bool(params.get("has_duration", False))

        # 1. Giữ nguyên thời gian MANUAL nếu đã chọn sẵn (trừ khi gửi kèm duration_s mới khi đang AUTO)
        existing_rem = int(round(self._traffic.get_remaining_seconds(node_id)))
        if existing_rem > 0 and not has_duration:
            hold_s = existing_rem
        else:
            hold_s = duration_s if duration_s > 0 else 120
            self._traffic.request_manual_override(node_id, duration_s=duration_s)
            if self._on_mode_changed:
                self._on_mode_changed(node_id, "MANUAL", time.time() + hold_s)

        # 2. Gửi lệnh bật/tắt quạt xuống đúng node qua Serial/ESP-NOW
        cmd = self._command_manager.send_command(
            target_node_id=node_id,
            action="fan.set",
            parameters={
                "enabled": params["enabled"],
                "duration_s": hold_s if params["enabled"] else 0,
                "reason": "CoreIoT RPC manual control",
            },
        )
        cmd_id = self._extract_cmd_id(cmd)
        if not cmd_id:
            logger.error("[CommandRPC] Không lấy được command_id khi gửi lệnh xuống %s", node_id)
            self._publish_rpc_ack(
                parsed,
                success=False,
                error="Failed to enqueue command to node",
            )
            return

        with self._lock:
            self._pending_rpcs[cmd_id] = {
                "request_id": request_id,
                "parsed_cmd": parsed,
                "created_at": time.monotonic(),
            }

        # Phản hồi xác nhận ngay để giao diện CoreIoT không bị Request timeout
        extra_values: dict[str, Any] = {"manual_remaining_s": hold_s}
        if self._get_control_mode:
            extra_values["control_mode"] = self._get_control_mode(node_id)
        self._publish_rpc_ack(parsed, success=True, extra_values=extra_values)

        if self._on_rpc_executed:
            self._on_rpc_executed(node_id, "fan.set", params)

        logger.info(
            "[CommandRPC] Đã gửi lệnh fan.set xuống %s (command_id=%s, request_id=%s, params=%s)",
            node_id,
            cmd_id,
            request_id,
            params,
        )

    def _execute_mode_set(self, parsed: dict[str, Any]) -> None:
        node_id = parsed["node_id"]
        params = parsed["params"]
        request_id = parsed["request_id"]
        manual = bool(params.get("manual", False))
        duration_s = int(params.get("duration_s", 120 if manual else 0))

        if manual:
            if duration_s <= 0:
                duration_s = 120
            manual_until = time.time() + duration_s
            self._traffic.request_manual_override(node_id, duration_s=duration_s)
            new_mode = "MANUAL"
        else:
            manual_until = 0.0
            self._traffic.clear_manual_override(node_id)
            new_mode = "AUTO"

        if self._on_mode_changed:
            self._on_mode_changed(node_id, new_mode, manual_until)

        self._publish_rpc_ack(
            parsed,
            success=True,
            extra_values={
                "control_mode": new_mode,
                "manual_remaining_s": duration_s if manual else 0,
            },
        )

        if self._on_rpc_executed:
            self._on_rpc_executed(node_id, "mode.set", params)

        logger.info(
            "[CommandRPC] Đã xử lý mode.set cho %s -> %s (duration_s=%s, request_id=%s)",
            node_id,
            new_mode,
            duration_s,
            request_id,
        )

    def _execute_ota_start(self, parsed: dict[str, Any]) -> None:
        params = parsed["params"]
        node_id = str(params.get("target_node_id") or parsed["node_id"]).strip()
        request_id = parsed["request_id"]

        if self._ota_manager is None:
            self._publish_rpc_ack(parsed, success=False, error="OTAManager not configured")
            return

        if getattr(self._ota_manager, "is_busy", False):
            self._publish_rpc_ack(parsed, success=False, error="OTA is already in progress")
            return

        firmware_source = str(params.get("firmware_source") or "").strip()
        firmware_b64 = str(params.get("firmware_b64") or "").strip()

        if firmware_b64:
            try:
                raw_b64 = firmware_b64.split(",", 1)[-1]
                file_bytes = base64.b64decode(raw_b64)
                safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", Path(params.get("filename", "coreiot_ota.bin")).name)
                if not safe_name.lower().endswith(".bin"):
                    safe_name += ".bin"
                download_dir: Path = self._ota_manager.download_dir
                download_dir.mkdir(parents=True, exist_ok=True)
                saved_path = download_dir / safe_name
                saved_path.write_bytes(file_bytes)
                firmware_source = str(saved_path)
            except Exception as exc:
                logger.error("[CommandRPC] Lỗi giải mã firmware base64 cho %s: %s", node_id, exc)
                self._publish_rpc_ack(parsed, success=False, error="Invalid base64 firmware")
                return

        if not firmware_source:
            self._publish_rpc_ack(parsed, success=False, error="Missing firmware path or URL")
            return

        started = bool(self._ota_manager.start_ota(node_id, firmware_source))
        if not started:
            self._publish_rpc_ack(parsed, success=False, error="Failed to start OTA")
            return

        self._publish_rpc_ack(parsed, success=True)
        if self._on_rpc_executed:
            self._on_rpc_executed(
                node_id,
                "ota.start",
                {"firmware_source": firmware_source, "rpc_source_node": parsed["node_id"]},
            )

        logger.info(
            "[CommandRPC] Đã kích hoạt OTA cho %s từ CoreIoT (source=%s, request_id=%s)",
            node_id,
            firmware_source,
            request_id,
        )

    def handle_command_ack(self, ack_event: dict[str, Any]) -> None:
        """Đối chiếu ACK từ phần cứng để ghi nhận hoàn tất lệnh."""
        raw = ack_event.model_dump() if hasattr(ack_event, "model_dump") else ack_event.get("ack", ack_event)
        cmd_id = self._extract_cmd_id(raw)
        if not cmd_id:
            return

        with self._lock:
            pending = self._pending_rpcs.pop(cmd_id, None)

        if not pending:
            return

        if isinstance(raw, dict):
            status = str(raw.get("status", "OK")).upper()
            success = raw.get("ok", status in {"OK", "ACK", "SUCCESS"})
        else:
            status = str(getattr(raw, "status", "OK")).upper()
            success = getattr(raw, "ok", status in {"OK", "ACK", "SUCCESS"})

        logger.info(
            "[CommandRPC] Phần cứng đã ACK phiên RPC request_id=%s (command_id=%s, success=%s)",
            pending["request_id"],
            cmd_id,
            success,
        )

    def handle_timeout(self, failed_commands: list[Any]) -> None:
        """Dọn dẹp các phiên RPC quá hạn từ CommandManager."""
        if not failed_commands:
            return

        for item in failed_commands:
            cmd_id = self._extract_cmd_id(item)
            if not cmd_id:
                continue

            with self._lock:
                pending = self._pending_rpcs.pop(cmd_id, None)

            if not pending:
                continue

            logger.warning(
                "[CommandRPC] Phiên RPC request_id=%s (command_id=%s) quá hạn ACK từ node",
                pending["request_id"],
                cmd_id,
            )
