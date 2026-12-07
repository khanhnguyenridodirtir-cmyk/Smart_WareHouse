from typing import Any, Optional
from app.config import TELEMETRY_TOPIC,RPC_RESPONSE_PREFIX

class DataTransform:
    """Chuẩn hóa định dạng dữ liệu giữa PC Gateway và nền tảng CoreIoT."""

    

    @staticmethod
    def _is_valid_temp(value: Any) -> bool:
        if not isinstance(value, (int, float)):
            return False
        return -40.0 <= float(value) <= 85.0

    @staticmethod
    def _is_valid_humidity(value: Any) -> bool:
        if not isinstance(value, (int, float)):
            return False
        return 0.0 <= float(value) <= 100.0

    @staticmethod
    def _normalize_bool(value: Any) -> bool:
        value = getattr(value, "value", value)
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return value != 0
        if isinstance(value, str):
            return value.strip().upper() in {"ON", "TRUE", "1", "HIGH"}
        return False

    def map_telemetry(self, node_id: str, data: dict[str, Any]) -> dict[str, Any]:
        """Chuyển gói cảm biến nội bộ thành cặp key-value chuẩn Dashboard CoreIoT."""
        mapped: dict[str, Any] = {}

        if node_id == "grain-01":
            air_temp = data.get("air_temperature_c", data.get("temperature"))
            if self._is_valid_temp(air_temp):
                mapped["air_temperature_c"] = round(float(air_temp), 2)

            grain_temp = data.get(
                "grain_temperature_c",
                data.get("temperature_object", data.get("grain_temp")),
            )
            if self._is_valid_temp(grain_temp):
                mapped["grain_temperature_c"] = round(float(grain_temp), 2)

            air_hum = data.get("air_humidity_pct", data.get("humidity"))
            if self._is_valid_humidity(air_hum):
                mapped["air_humidity_pct"] = round(float(air_hum), 2)

            if "fan_status" in data or "fan" in data:
                raw_fan = data.get("fan_status", data.get("fan"))
                mapped["fan_status"] = self._normalize_bool(raw_fan)

        elif node_id == "outdoor-01":
            out_temp = data.get(
                "outdoor_temperature_c",
                data.get("temperature_out", data.get("temperature")),
            )
            if self._is_valid_temp(out_temp):
                mapped["outdoor_temperature_c"] = round(float(out_temp), 2)

            out_hum = data.get(
                "outdoor_humidity_pct",
                data.get("humidity_out", data.get("humidity")),
            )
            if self._is_valid_humidity(out_hum):
                mapped["outdoor_humidity_pct"] = round(float(out_hum), 2)

        return mapped

    def map_ai_result(self, ai_data: dict[str, Any]) -> dict[str, Any]:
        """Quy đổi AIResult (mold_risk_level 0/1/2) sang chuẩn mold_risk ('LOW' / 'HIGH')."""
        raw_risk = ai_data.get(
            "mold_risk_level",
            ai_data.get("mold_risk", ai_data.get("mold_risk_label", 0)),
        )
        if isinstance(raw_risk, int):
            risk_str = "LOW" if raw_risk == 0 else "HIGH"
        else:
            normalized = str(raw_risk).strip().upper()
            risk_str = "LOW" if normalized in {"SAFE", "LOW", "0"} else "HIGH"
        return {"mold_risk": risk_str}

    def map_node_status(self, node_states: dict[str, str]) -> dict[str, Any]:
        """Gom trạng thái từng node thành biến node_status tổng thể."""
        if not node_states:
            return {"node_status": "OFFLINE"}
        all_online = all(
            str(state).strip().upper() == "ONLINE" for state in node_states.values()
        )
        return {"node_status": "ONLINE" if all_online else "OFFLINE"}

    def parse_rpc_command(
        self, topic: str, raw_payload: dict[str, Any]
    ) -> Optional[dict[str, Any]]:
        """Bóc tách gói RPC thô từ CoreIoT thành cấu trúc lệnh sạch cho CommandRPC."""
        request_id = topic.rsplit("/", 1)[-1].strip()
        method = str(raw_payload.get("method", "")).strip()
        params = raw_payload.get("params", {})

        if not request_id or not method:
            return None

        if method == "fan.set":
            if isinstance(params, dict):
                enabled = self._normalize_bool(params.get("enabled", False))
                duration_s = int(params.get("duration_s", 60 if enabled else 0))
            else:
                enabled = self._normalize_bool(params)
                duration_s = 60 if enabled else 0

            return {
                "request_id": request_id,
                "node_id": "grain-01",
                "method": "fan.set",
                "params": {
                    "enabled": enabled,
                    "duration_s": max(0, duration_s),
                },
            }

        return None

    def build_rpc_ack_packets(
        self,
        request_id: str,
        parsed_cmd: dict[str, Any],
        success: bool,
        error: str = "",
    ) -> list[tuple[str, dict[str, Any]]]:
        """Đóng gói phản hồi xác nhận RPC và gói đồng bộ trạng thái thiết bị."""
        response_topic = f"{RPC_RESPONSE_PREFIX}/{request_id}"
        response_body: dict[str, Any] = {"ok": success}
        if not success and error:
            response_body["error"] = error

        packets: list[tuple[str, dict[str, Any]]] = [(response_topic, response_body)]

        if success and parsed_cmd.get("method") == "fan.set":
            enabled = bool(parsed_cmd.get("params", {}).get("enabled", False))
            packets.append((TELEMETRY_TOPIC, {"fan_status": enabled}))

        return packets