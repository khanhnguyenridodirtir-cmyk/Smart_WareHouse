from collections import deque
from datetime import datetime
import threading
from typing import Any, Optional


class DashboardTransform:
    """
    Chuẩn hóa dữ liệu giữa các service nội bộ của PC Gateway và giao diện Local Web.
    Tự động quản lý danh sách các khu kho (grain-*) và trạm thời tiết ngoài trời (outdoor-01).
    """

    def __init__(self, max_history_points: int = 120, max_command_logs: int = 50) -> None:
        self._lock = threading.Lock()
        self._max_history_points = max_history_points

        # Lưu trữ trạng thái động của từng kho (tự động thêm khi có grain-* mới gửi dữ liệu)
        self._zones: dict[str, dict[str, Any]] = {}
        self._zone_order: list[str] = []

        # Trạm thời tiết ngoài trời dùng chung cho toàn bộ nhà kho
        self._outdoor: dict[str, Any] = {
            "node_id": "outdoor-01",
            "online": False,
            "temperature": None,
            "humidity": None,
            "updated_at": None,
        }

        # Bộ đệm lịch sử phục vụ vẽ biểu đồ tức thời
        self._history: dict[str, deque[dict[str, Any]]] = {
            "outdoor-01": deque(maxlen=max_history_points)
        }
        self._command_logs: deque[dict[str, Any]] = deque(maxlen=max_command_logs)

    @staticmethod
    def to_dict(obj: Any) -> dict[str, Any]:
        if obj is None:
            return {}
        if isinstance(obj, dict):
            return obj
        if hasattr(obj, "model_dump"):
            return obj.model_dump(mode="json")
        if hasattr(obj, "dict"):
            return obj.dict()
        return vars(obj)

    def _ensure_zone_locked(self, node_id: str) -> dict[str, Any]:
        if node_id not in self._zones:
            self._zone_order.append(node_id)
            zone_index = len(self._zone_order)
            self._zones[node_id] = {
                "node_id": node_id,
                "display_name": f"Kho {zone_index}",
                "visible": True,
                "online": False,
                "temperature": None,
                "temperature_object": None,
                "humidity": None,
                "air_quality": None,
                "fan_status": False,
                "updated_at": None,
                "ai": {
                    "mold_risk_level": 0,
                    "mold_risk_label": "SAFE",
                    "ssl_days": None,
                    "emc": None,
                    "ah_in": None,
                    "ah_out": None,
                    "fan_recommended": False,
                    "reason": "Chờ dữ liệu đánh giá từ mô hình AI...",
                    "is_simulated": False,
                },
                "control": {
                    "mode": "AUTO",
                    "remaining_s": 0.0,
                },
            }
            self._history[node_id] = deque(maxlen=self._max_history_points)
        return self._zones[node_id]

    def register_known_node(self, node_id: str, visible: bool = True) -> Optional[dict[str, Any]]:
        if not node_id or node_id.startswith("outdoor"):
            return None
        with self._lock:
            zone = self._ensure_zone_locked(node_id)
            zone["visible"] = bool(visible)
            return self._clone_zone(zone)

    def set_zone_visibility(self, node_id: str, visible: bool) -> Optional[dict[str, Any]]:
        if not node_id or node_id.startswith("outdoor"):
            return None
        with self._lock:
            if node_id not in self._zones:
                return None
            self._zones[node_id]["visible"] = bool(visible)
            return self._clone_zone(self._zones[node_id])

    def remove_zone(self, node_id: str) -> bool:
        if not node_id or node_id.startswith("outdoor"):
            return False
        with self._lock:
            existed = node_id in self._zones
            self._zones.pop(node_id, None)
            if node_id in self._zone_order:
                self._zone_order.remove(node_id)
            self._history.pop(node_id, None)
            return existed

    def update_telemetry(self, node_id: str, raw_data: dict[str, Any]) -> dict[str, Any]:
        now_label = datetime.now().strftime("%H:%M:%S")
        with self._lock:
            if node_id.startswith("outdoor"):
                temp = raw_data.get("temperature_out", raw_data.get("temperature"))
                hum = raw_data.get("humidity_out", raw_data.get("humidity"))
                self._outdoor["node_id"] = node_id
                self._outdoor["online"] = True
                if isinstance(temp, (int, float)):
                    self._outdoor["temperature"] = round(float(temp), 2)
                if isinstance(hum, (int, float)):
                    self._outdoor["humidity"] = round(float(hum), 2)
                self._outdoor["updated_at"] = now_label

                self._history.setdefault("outdoor-01", deque(maxlen=self._max_history_points)).append(
                    {
                        "time": now_label,
                        "temperature": self._outdoor["temperature"],
                        "humidity": self._outdoor["humidity"],
                    }
                )
                return {"type": "outdoor", "outdoor": dict(self._outdoor)}

            zone = self._ensure_zone_locked(node_id)
            zone["online"] = True
            zone["updated_at"] = now_label

            temp_air = raw_data.get("temperature")
            temp_grain = raw_data.get("temperature_object", temp_air)
            hum = raw_data.get("humidity")
            air_q = raw_data.get("air_quality")
            fan_raw = raw_data.get("fan_status", False)

            if isinstance(temp_air, (int, float)):
                zone["temperature"] = round(float(temp_air), 2)
            if isinstance(temp_grain, (int, float)):
                zone["temperature_object"] = round(float(temp_grain), 2)
            if isinstance(hum, (int, float)):
                zone["humidity"] = round(float(hum), 2)
            if isinstance(air_q, (int, float)):
                zone["air_quality"] = round(float(air_q), 1)

            if isinstance(fan_raw, bool):
                zone["fan_status"] = fan_raw
            else:
                fan_val = getattr(fan_raw, "value", fan_raw)
                zone["fan_status"] = str(fan_val).strip().upper() in {"ON", "TRUE", "1"}

            self._history[node_id].append(
                {
                    "time": now_label,
                    "temperature": zone["temperature"],
                    "temperature_object": zone["temperature_object"],
                    "humidity": zone["humidity"],
                    "outdoor_temperature": self._outdoor["temperature"],
                    "outdoor_humidity": self._outdoor["humidity"],
                }
            )
            return {"type": "zone", "zone": self._clone_zone(zone)}

    def update_ai_result(self, ai_data: dict[str, Any]) -> Optional[dict[str, Any]]:
        node_id = str(ai_data.get("node_id", ""))
        if not node_id or node_id.startswith("outdoor"):
            return None

        with self._lock:
            zone = self._ensure_zone_locked(node_id)
            zone["ai"] = {
                "mold_risk_level": int(ai_data.get("mold_risk_level", 0)),
                "mold_risk_label": str(ai_data.get("mold_risk_label", "SAFE")),
                "ssl_days": round(float(ai_data["ssl_days"]), 1)
                if ai_data.get("ssl_days") is not None
                else None,
                "emc": round(float(ai_data["emc"]), 2)
                if ai_data.get("emc") is not None
                else None,
                "ah_in": round(float(ai_data["ah_in"]), 2)
                if ai_data.get("ah_in") is not None
                else None,
                "ah_out": round(float(ai_data["ah_out"]), 2)
                if ai_data.get("ah_out") is not None
                else None,
                "fan_recommended": bool(ai_data.get("fan_recommended", False)),
                "reason": str(ai_data.get("reason", "")),
                "is_simulated": bool(ai_data.get("is_simulated", False)),
            }
            return self._clone_zone(zone)

    def update_node_status(self, node_id: str, is_online: bool) -> dict[str, Any]:
        with self._lock:
            if node_id.startswith("outdoor"):
                self._outdoor["online"] = is_online
                return {"type": "outdoor", "outdoor": dict(self._outdoor)}
            zone = self._ensure_zone_locked(node_id)
            zone["online"] = is_online
            return {"type": "zone", "zone": self._clone_zone(zone)}

    def update_fan_status(self, node_id: str, enabled: bool) -> Optional[dict[str, Any]]:
        if not node_id or node_id.startswith("outdoor"):
            return None
        with self._lock:
            zone = self._ensure_zone_locked(node_id)
            zone["fan_status"] = bool(enabled)
            return {"type": "zone", "zone": self._clone_zone(zone)}

    def sync_control_modes(self, dataflow_traffic: Any) -> list[dict[str, Any]]:
        """Đồng bộ trạng thái AUTO / MANUAL từ DataflowTraffic cho tất cả các kho."""
        updated: list[dict[str, Any]] = []
        with self._lock:
            for node_id, zone in self._zones.items():
                rem = float(dataflow_traffic.get_remaining_seconds(node_id)) if dataflow_traffic else 0.0
                new_mode = "MANUAL" if rem > 0 else "AUTO"
                prev_mode = zone["control"]["mode"]
                prev_rem = zone["control"]["remaining_s"]
                zone["control"] = {"mode": new_mode, "remaining_s": rem}
                if new_mode != prev_mode or abs(rem - prev_rem) >= 0.5:
                    updated.append(
                        {
                            "node_id": node_id,
                            "mode": new_mode,
                            "remaining_s": rem,
                        }
                    )
        return updated

    def format_ota_status(self, ota_manager: Any) -> dict[str, Any]:
        """Đọc trực tiếp trạng thái và tiến độ nạp firmware từ OTAManager."""
        if ota_manager is None:
            return {
                "is_busy": False,
                "state": "idle",
                "target_node_id": None,
                "current_chunk": 0,
                "total_chunks": 0,
                "percent": 0.0,
                "last_result": None,
                "last_target_node_id": None,
                "last_message": "",
                "last_total_chunks": 0,
            }

        state_val = getattr(ota_manager.state, "value", str(ota_manager.state))
        total = int(getattr(ota_manager, "total_chunks", 0) or 0)
        idx = int(getattr(ota_manager, "current_chunk_idx", 0) or 0)
        is_busy = bool(getattr(ota_manager, "is_busy", False))

        if not is_busy or total <= 0:
            percent = 0.0
            current_display = 0
        elif state_val == "sending_end":
            percent = 100.0
            current_display = total
        elif state_val == "sending_chunks":
            current_display = min(total, idx + 1)
            percent = round((current_display / total) * 100.0, 1)
        else:
            current_display = 0
            percent = 0.0

        return {
            "is_busy": is_busy,
            "state": state_val,
            "target_node_id": getattr(ota_manager, "target_node_id", None),
            "current_chunk": current_display,
            "total_chunks": total,
            "percent": percent,
            "last_result": getattr(ota_manager, "last_result", None),
            "last_target_node_id": getattr(ota_manager, "last_target_node_id", None),
            "last_message": getattr(ota_manager, "last_message", ""),
            "last_total_chunks": int(getattr(ota_manager, "last_total_chunks", 0) or 0),
        }

    def append_command_log(
        self,
        node_id: str,
        action: str,
        detail: str,
        source: str,
        status: str,
        command_id: str = "",
    ) -> dict[str, Any]:
        entry = {
            "time": datetime.now().strftime("%H:%M:%S"),
            "command_id": command_id,
            "node_id": node_id,
            "action": action,
            "detail": detail,
            "source": source,
            "status": status,
        }
        with self._lock:
            self._command_logs.appendleft(entry)
        return entry

    def update_command_log_status(self, command_id: str, status: str) -> Optional[dict[str, Any]]:
        if not command_id:
            return None
        with self._lock:
            for item in self._command_logs:
                if item.get("command_id") == command_id:
                    item["status"] = status
                    return dict(item)
        return None

    def get_history(self, node_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._history.get(node_id, []))

    def build_full_snapshot(
        self,
        ota_manager: Any = None,
        serial_client: Any = None,
        cloud_cuc: Any = None,
    ) -> dict[str, Any]:
        with self._lock:
            zones_list = [self._clone_zone(self._zones[nid]) for nid in self._zone_order]
            outdoor_copy = dict(self._outdoor)
            logs_copy = list(self._command_logs)

        serial_connected = bool(serial_client.is_connected()) if serial_client else False
        cloud_connected = bool(cloud_cuc.cloud.is_connected()) if (cloud_cuc and hasattr(cloud_cuc, "cloud")) else False

        return {
            "gateway": {
                "serial_connected": serial_connected,
                "cloud_connected": cloud_connected,
                "total_zones": len(zones_list),
            },
            "outdoor": outdoor_copy,
            "zones": zones_list,
            "ota": self.format_ota_status(ota_manager),
            "command_logs": logs_copy,
        }

    @staticmethod
    def _clone_zone(zone: dict[str, Any]) -> dict[str, Any]:
        return {
            **zone,
            "ai": dict(zone["ai"]),
            "control": dict(zone["control"]),
        }