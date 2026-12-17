import logging
from pathlib import Path
import re
from typing import Any, Optional
from app.core.dataflow_traffic import DataflowTraffic
from app.dashboard.dashboard_transform import DashboardTransform

logger = logging.getLogger(__name__)


class DashboardCommand:
    """
    Tiếp nhận thao tác từ giao diện Local Web và định tuyến tới đúng module nghiệp vụ:
    DataflowTraffic, CommandManager, OTAManager, AIController.
    """

    def __init__(
        self,
        command_manager: Any,
        dataflow_traffic: DataflowTraffic,
        transformer: DashboardTransform,
        ota_manager: Any = None,
        ai_controller: Any = None,
        health_monitor: Any = None,
        cloud_cuc: Any = None,
        database: Any = None,
    ) -> None:
        self._command_manager = command_manager
        self._traffic = dataflow_traffic
        self._transformer = transformer
        self._ota_manager = ota_manager
        self._ai_controller = ai_controller
        self._health_monitor = health_monitor
        self._cloud_cuc = cloud_cuc
        self._database = database

    def control_fan(
        self, node_id: str, enabled: bool, duration_s: int = 120
    ) -> dict[str, Any]:
        """Điều khiển quạt thủ công có đăng ký giữ quyền ưu tiên qua DataflowTraffic."""
        hold_s = max(0, int(duration_s))
        logger.info(
            "[DashboardCommand] Web -> fan.set | node=%s | enabled=%s | hold=%ss",
            node_id,
            enabled,
            hold_s,
        )
        self._traffic.request_manual_override(node_id, duration_s=hold_s)

        cmd = self._command_manager.send_command(
            target_node_id=node_id,
            action="fan.set",
            parameters={
                "enabled": bool(enabled),
                "duration_s": hold_s,
                "reason": "Local Dashboard manual control",
            },
            source="local_dashboard",
        )
        cmd_id = getattr(cmd, "command_id", "") if cmd is not None else ""
        detail = f"{'BẬT' if enabled else 'TẮT'} quạt (giữ {hold_s if enabled else 120}s)"

        if cmd is None:
            logger.warning("[DashboardCommand] Gửi Serial thất bại cho lệnh fan.set -> %s", node_id)
            log_entry = self._transformer.append_command_log(
                node_id=node_id,
                action="fan.set",
                detail=detail,
                source="Local Web",
                status="SERIAL_ERROR",
            )
            return {
                "ok": False,
                "message": f"Không gửi được lệnh tới {node_id} (kiểm tra kết nối cổng Serial)",
                "log": log_entry,
            }

        logger.info(
            "[DashboardCommand] Đã đẩy lệnh xuống Serial | cmd_id=%s | node=%s",
            cmd_id,
            node_id,
        )
        if self._cloud_cuc is not None:
            self._cloud_cuc.sync_local_control(
                node_id=node_id,
                control_mode="MANUAL",
                duration_s=hold_s if hold_s > 0 else 120,
                fan_status=bool(enabled),
            )
        log_entry = self._transformer.append_command_log(
            node_id=node_id,
            action="fan.set",
            detail=detail,
            source="Local Web",
            status="SENT",
            command_id=cmd_id,
        )
        return {
            "ok": True,
            "message": f"Đã gửi lệnh {'BẬT' if enabled else 'TẮT'} quạt tới {node_id}",
            "command_id": cmd_id,
            "log": log_entry,
        }
    def release_manual_override(self, node_id: str) -> dict[str, Any]:
        """Hủy giữ quyền thủ công để trả quyền điều khiển quạt ngay về AI."""
        self._traffic.clear_manual_override(node_id)
        if self._cloud_cuc is not None:
            self._cloud_cuc.sync_local_control(node_id=node_id, control_mode="AUTO")
        log_entry = self._transformer.append_command_log(
            node_id=node_id,
            action="mode.auto",
            detail="Trả quyền điều khiển quạt về chế độ AI tự động",
            source="Local Web",
            status="APPLIED",
        )
        return {
            "ok": True,
            "message": f"{node_id} đã chuyển về chế độ AUTO (AI)",
            "log": log_entry,
        }

    def set_simulation(
        self,
        node_id: str,
        enabled: bool,
        overrides: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Bật/tắt chế độ giả lập dữ liệu cảm biến cho AIController."""
        if self._ai_controller is None:
            return {"ok": False, "message": "AIController chưa được kết nối với Dashboard"}

        payload = overrides if enabled else None
        result = self._ai_controller.set_simulation(node_id, payload)
        if self._cloud_cuc is not None:
            sync_data = (
                dict(overrides)
                if (enabled and overrides)
                else (self._ai_controller.cache.get_grain_state(node_id) or {})
            )
            if sync_data:
                self._cloud_cuc.on_telemetry_received({"node_id": node_id, "data": sync_data})
        detail = (
            f"Bật giả lập (T={overrides.get('temperature')}°C, RH={overrides.get('humidity')}%)"
            if (enabled and overrides)
            else "Tắt giả lập, quay lại cảm biến thật"
        )
        log_entry = self._transformer.append_command_log(
            node_id=node_id,
            action="ai.sim",
            detail=detail,
            source="Local Web",
            status="APPLIED",
        )
        return {
            "ok": True,
            "message": detail,
            "result": self._transformer.to_dict(result) if result else None,
            "log": log_entry,
        }

    def start_ota_upload(
        self, target_node_id: str, filename: str, file_bytes: bytes
    ) -> dict[str, Any]:
        """Lưu file .bin người dùng chọn vào data/firmware/ và kích hoạt OTAManager."""
        if self._ota_manager is None:
            return {"ok": False, "message": "OTAManager chưa được khởi tạo"}

        if self._ota_manager.is_busy:
            return {
                "ok": False,
                "message": f"Hệ thống đang nạp OTA cho {self._ota_manager.target_node_id}, vui lòng chờ hoàn tất",
            }

        if not filename.lower().endswith(".bin"):
            return {"ok": False, "message": "Chỉ hỗ trợ định dạng firmware .bin"}

        if len(file_bytes) < 16 or file_bytes[0] != 0xE9:
            return {
                "ok": False,
                "message": "File firmware không hợp lệ (thiếu header 0xE9 của ESP32)",
            }

        safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", Path(filename).name)
        download_dir: Path = self._ota_manager.download_dir
        download_dir.mkdir(parents=True, exist_ok=True)
        saved_path = download_dir / safe_name
        saved_path.write_bytes(file_bytes)

        started = self._ota_manager.start_ota(target_node_id, str(saved_path))
        if not started:
            log_entry = self._transformer.append_command_log(
                node_id=target_node_id,
                action="ota.start",
                detail=f"Nạp {safe_name} ({len(file_bytes)} bytes)",
                source="Local Web",
                status="FAILED",
            )
            return {
                "ok": False,
                "message": f"Không thể bắt đầu nạp OTA cho {target_node_id} (kiểm tra kết nối Serial)",
                "log": log_entry,
            }

        log_entry = self._transformer.append_command_log(
            node_id=target_node_id,
            action="ota.start",
            detail=f"Bắt đầu nạp {safe_name} ({self._ota_manager.total_chunks} gói)",
            source="Local Web",
            status="IN_PROGRESS",
        )
        return {
            "ok": True,
            "message": f"Đang nạp firmware {safe_name} xuống {target_node_id}...",
            "log": log_entry,
        }

    def register_node(self, node_id: str) -> dict[str, Any]:
        """Đăng ký thêm node kho vào HealthMonitor.expected_nodes và hiển thị trên Dashboard."""
        cleaned = str(node_id or "").strip()
        if not re.fullmatch(r"[a-zA-Z0-9_-]{2,32}", cleaned):
            return {
                "ok": False,
                "message": "Mã node không hợp lệ (dùng 2–32 ký tự chữ, số, '-' hoặc '_', ví dụ: grain-02).",
            }
        if cleaned.startswith("outdoor"):
            return {
                "ok": False,
                "message": "Trạm ngoài trời dùng chung outdoor-01, chỉ đăng ký node kho (ví dụ: grain-02).",
            }

        if self._database is not None and hasattr(self._database, "register_node"):
            self._database.register_node(cleaned, node_type="grain", is_visible=True)

        added_to_health = True
        if self._health_monitor is not None:
            added_to_health = self._health_monitor.register_node(cleaned)

        zone = self._transformer.register_known_node(cleaned, visible=True)
        if not added_to_health:
            return {
                "ok": True,
                "already_exists": True,
                "zone": zone,
                "message": f"Node {cleaned} đã có sẵn trong danh sách giám sát.",
            }

        log_entry = self._transformer.append_command_log(
            node_id=cleaned,
            action="node.register",
            detail=f"Đăng ký giám sát kho {cleaned} vào expected_nodes",
            source="Local Web",
            status="APPLIED",
        )
        return {
            "ok": True,
            "already_exists": False,
            "zone": zone,
            "log": log_entry,
            "message": f"Đã đăng ký kho {cleaned} vào hệ thống giám sát.",
        }

    def remove_node(self, node_id: str) -> dict[str, Any]:
        """Xóa một kho đã đăng ký khỏi HealthMonitor.expected_nodes và Dashboard."""
        cleaned = str(node_id or "").strip()
        if not cleaned or cleaned.startswith("outdoor"):
            return {
                "ok": False,
                "message": "Không thể xóa trạm ngoài trời hoặc mã kho không hợp lệ.",
            }

        if self._database is not None and hasattr(self._database, "unregister_node"):
            self._database.unregister_node(cleaned)

        removed_health = False
        if self._health_monitor is not None:
            removed_health = self._health_monitor.unregister_node(cleaned)

        removed_zone = self._transformer.remove_zone(cleaned)
        if not removed_health and not removed_zone:
            return {
                "ok": False,
                "message": f"Không tìm thấy kho {cleaned} trong hệ thống.",
            }

        log_entry = self._transformer.append_command_log(
            node_id=cleaned,
            action="node.unregister",
            detail=f"Xóa kho {cleaned} khỏi expected_nodes và Dashboard",
            source="Local Web",
            status="APPLIED",
        )
        return {
            "ok": True,
            "node_id": cleaned,
            "log": log_entry,
            "message": f"Đã xóa kho {cleaned}.",
        }

    def set_node_visibility(self, node_id: str, visible: bool) -> dict[str, Any]:
        """Bật/tắt hiển thị kho trên Local Dashboard và lưu trạng thái vào Database."""
        cleaned = str(node_id or "").strip()
        if not cleaned or cleaned.startswith("outdoor"):
            return {"ok": False, "message": "Mã kho không hợp lệ."}

        zone = self._transformer.set_zone_visibility(cleaned, bool(visible))
        if zone is None:
            return {"ok": False, "message": f"Không tìm thấy kho {cleaned}."}

        if self._database is not None and hasattr(self._database, "set_node_visibility"):
            self._database.set_node_visibility(cleaned, bool(visible))

        action_label = "Hiện" if visible else "Ẩn"
        log_entry = self._transformer.append_command_log(
            node_id=cleaned,
            action="node.visibility",
            detail=f"{action_label} kho {cleaned} trên Local Dashboard",
            source="Local Web",
            status="APPLIED",
        )
        return {
            "ok": True,
            "zone": zone,
            "log": log_entry,
            "message": f"Đã {action_label.lower()} kho {cleaned}.",
        }