import logging
import threading
import time
from typing import Any, Callable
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
    ) -> None:
        self._cloud = cloud_client
        self._transformer = transformer
        self._command_manager = command_manager
        self._traffic = dataflow_traffic

        self._lock = threading.Lock()
        self._pending_rpcs: dict[str, dict[str, Any]] = {}
        self._handlers: dict[str, Callable[[dict[str, Any]], None]] = {
            "fan.set": self._execute_fan_set,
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

    def send_command_rpc(self, topic: str, raw_payload: dict[str, Any]) -> None:
        """Đón gói RPC thô từ CloudCoreIoT, biên dịch và định tuyến thực thi."""
        parsed = self._transformer.parse_rpc_command(topic, raw_payload)
        if not parsed:
            logger.warning("[CommandRPC] Bỏ qua gói RPC không hỗ trợ: topic=%s, payload=%s", topic, raw_payload)
            return

        handler = self._handlers.get(parsed["method"])
        if not handler:
            logger.warning("[CommandRPC] Method chưa hỗ trợ: %r (parsed=%s)", parsed["method"], parsed)
            packets = self._transformer.build_rpc_ack_packets(
                parsed["request_id"], parsed, success=False, error="Unsupported method"
            )
            for out_topic, out_payload in packets:
                logger.info("[CommandRPC] Gửi RPC error lên %r: %s", out_topic, out_payload)
                self._cloud.publish(out_topic, out_payload)
            return

        handler(parsed)

    def _execute_fan_set(self, parsed: dict[str, Any]) -> None:
        node_id = parsed["node_id"]
        params = parsed["params"]
        request_id = parsed["request_id"]

        # 1. Đăng ký giữ quyền thủ công với trọng tài DataflowTraffic
        self._traffic.request_manual_override(node_id, duration_s=params["duration_s"])

        # 2. Gọi CommandManager đúng chuẩn từ khóa của hệ thống
        cmd = self._command_manager.send_command(
            target_node_id=node_id,
            action="fan.set",
            parameters={
                "enabled": params["enabled"],
                "duration_s": params["duration_s"],
                "reason": "CoreIoT RPC manual control",
            },
        )
        cmd_id = self._extract_cmd_id(cmd)
        if not cmd_id:
            logger.error("[CommandRPC] Không lấy được command_id khi gửi lệnh xuống %s", node_id)
            return

        with self._lock:
            self._pending_rpcs[cmd_id] = {
                "request_id": request_id,
                "parsed_cmd": parsed,
                "created_at": time.monotonic(),
            }

        logger.info(
            "[CommandRPC] Đã gửi lệnh fan.set xuống %s (command_id=%s, request_id=%s, params=%s)",
            node_id,
            cmd_id,
            request_id,
            params,
        )

    def handle_command_ack(self, ack_event: dict[str, Any]) -> None:
        """Đối chiếu ACK từ phần cứng; nếu thuộc phiên RPC thì đóng gói phản hồi lên Cloud."""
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
            error_msg = str(raw.get("error", "")) if not success else ""
        else:
            status = str(getattr(raw, "status", "OK")).upper()
            success = getattr(raw, "ok", status in {"OK", "ACK", "SUCCESS"})
            error_msg = str(getattr(raw, "error", "")) if not success else ""

        packets = self._transformer.build_rpc_ack_packets(
            request_id=pending["request_id"],
            parsed_cmd=pending["parsed_cmd"],
            success=bool(success),
            error=error_msg,
        )
        for topic, payload in packets:
            self._cloud.publish(topic, payload)

        logger.info(
            "[CommandRPC] Hoàn tất phiên RPC request_id=%s (command_id=%s, success=%s)",
            pending["request_id"],
            cmd_id,
            success,
        )

    def handle_timeout(self, failed_commands: list[Any]) -> None:
        """Xử lý danh sách lệnh quá hạn từ CommandManager để báo lỗi về Dashboard."""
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

            packets = self._transformer.build_rpc_ack_packets(
                request_id=pending["request_id"],
                parsed_cmd=pending["parsed_cmd"],
                success=False,
                error="Device timeout (no ACK from node)",
            )
            for topic, payload in packets:
                self._cloud.publish(topic, payload)

            logger.warning(
                "[CommandRPC] Phiên RPC request_id=%s (command_id=%s) bị timeout",
                pending["request_id"],
                cmd_id,
            )