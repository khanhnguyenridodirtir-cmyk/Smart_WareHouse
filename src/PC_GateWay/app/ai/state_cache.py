from collections import deque
from datetime import datetime
from typing import Any, Optional


class StateCache:
    """Lưu trạng thái cảm biến gần nhất, cửa sổ trượt nhiệt độ và cấu hình giả lập."""

    def __init__(self, window_size: int = 10) -> None:
        self._latest_grain: dict[str, dict[str, Any]] = {}
        self._latest_outdoor: Optional[dict[str, Any]] = None
        self._temp_history: dict[str, deque[tuple[float, float]]] = {}
        self._sim_overrides: dict[str, dict[str, Any]] = {}

        self.window_size = window_size

    def update(self, node_id: str, timestamp_iso: str, data: dict[str, Any]) -> None:
        ts_sec = self._parse_timestamp(timestamp_iso)

        if node_id.startswith("outdoor"):
            self._latest_outdoor = {"timestamp": timestamp_iso, "data": dict(data)}
            return

        # Phòng vệ lỗi phần cứng DS18B20 (-127°C): lấy tạm nhiệt độ không khí kho
        clean_data = dict(data)
        if clean_data.get("temperature_object", -127) <= -50.0:
            clean_data["temperature_object"] = clean_data.get("temperature", 30.0)

        self._latest_grain[node_id] = {
            "timestamp": timestamp_iso,
            "data": clean_data,
        }

        history = self._temp_history.setdefault(node_id, deque(maxlen=self.window_size))
        history.append((ts_sec, float(clean_data["temperature_object"])))

    def set_simulation(self, node_id: str, override_data: Optional[dict[str, Any]]) -> None:
        """
        Bật/tắt chế độ giả lập cho nút bấm trên Dashboard.
        Truyền override_data=None để quay về dữ liệu cảm biến thật.
        """
        if override_data is None:
            self._sim_overrides.pop(node_id, None)
        else:
            self._sim_overrides[node_id] = dict(override_data)

    def is_simulated(self, node_id: str) -> bool:
        return node_id in self._sim_overrides

    def get_grain_state(self, node_id: str) -> Optional[dict[str, Any]]:
        base = self._latest_grain.get(node_id)
        if base is None and node_id not in self._sim_overrides:
            return None

        merged = dict(base["data"]) if base else {}
        if node_id in self._sim_overrides:
            merged.update(self._sim_overrides[node_id])
        return merged

    def get_outdoor_state(self) -> Optional[dict[str, Any]]:
        return self._latest_outdoor["data"] if self._latest_outdoor else None

    def get_temp_rate_per_min(self, node_id: str) -> float:
        """Tính tốc độ tăng nhiệt (°C/phút) từ cửa sổ trượt."""
        if node_id in self._sim_overrides and "temp_rate" in self._sim_overrides[node_id]:
            return float(self._sim_overrides[node_id]["temp_rate"])

        history = self._temp_history.get(node_id)
        if not history or len(history) < 2:
            return 0.0

        t0, temp0 = history[0]
        t1, temp1 = history[-1]
        dt_min = (t1 - t0) / 60.0
        if dt_min <= 0.01:
            return 0.0
        return round((temp1 - temp0) / dt_min, 3)

    @staticmethod
    def _parse_timestamp(ts_iso: str) -> float:
        try:
            return datetime.fromisoformat(ts_iso.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return 0.0