import time
from typing import Any, Optional
from app.config import (
    GATEWAY_RPC_TOPIC,
    RPC_RESPONSE_PREFIX,
    TELEMETRY_TOPIC,
)


class DataTransform:
    """Chuẩn hóa định dạng dữ liệu giữa PC Gateway và nền tảng CoreIoT (Gateway MQTT API)."""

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

    @staticmethod
    def get_device_type(node_id: str) -> str:
        """Trả về Device Profile type trên CoreIoT theo node_id."""
        if node_id.startswith("outdoor"):
            return "Outdoor Station"
        return "Grain Node"

    def build_connect_payload(self, node_id: str) -> dict[str, str]:
        """Đóng gói bản tin khai báo thiết bị con lên v1/gateway/connect."""
        return {
            "device": node_id,
            "type": self.get_device_type(node_id),
        }

    def build_disconnect_payload(self, node_id: str) -> dict[str, str]:
        """Đóng gói bản tin ngắt kết nối thiết bị con lên v1/gateway/disconnect."""
        return {"device": node_id}

    @staticmethod
    def wrap_gateway_telemetry(
        node_id: str,
        values: dict[str, Any],
        ts_ms: Optional[int] = None,
    ) -> dict[str, list[dict[str, Any]]]:
        """Đóng gói telemetry theo chuẩn ThingsBoard/CoreIoT Gateway API."""
        timestamp_ms = ts_ms if ts_ms is not None else int(time.time() * 1000)
        return {
            node_id: [
                {
                    "ts": timestamp_ms,
                    "values": values,
                }
            ]
        }

    def map_telemetry_values(self, node_id: str, data: dict[str, Any]) -> dict[str, Any]:
        """Chuyển gói cảm biến nội bộ thành dict values chuẩn CoreIoT cho từng node."""
        values: dict[str, Any] = {}

        if node_id.startswith("grain"):
            air_temp = data.get("air_temperature_c", data.get("temperature"))
            if self._is_valid_temp(air_temp):
                values["air_temperature_c"] = round(float(air_temp), 2)

            grain_temp = data.get(
                "grain_temperature_c",
                data.get("temperature_object", data.get("grain_temp")),
            )
            if self._is_valid_temp(grain_temp):
                values["grain_temperature_c"] = round(float(grain_temp), 2)

            air_hum = data.get("air_humidity_pct", data.get("humidity"))
            if self._is_valid_humidity(air_hum):
                values["air_humidity_pct"] = round(float(air_hum), 2)

            air_quality = data.get("air_quality_ppm", data.get("air_quality"))
            if isinstance(air_quality, (int, float)) and not isinstance(air_quality, bool) and float(air_quality) >= 0.0:
                values["air_quality_ppm"] = round(float(air_quality), 1)

            if "fan_status" in data or "fan" in data:
                raw_fan = data.get("fan_status", data.get("fan"))
                values["fan_status"] = self._normalize_bool(raw_fan)

        elif node_id.startswith("outdoor"):
            out_temp = data.get(
                "outdoor_temperature_c",
                data.get("temperature_out", data.get("temperature")),
            )
            if self._is_valid_temp(out_temp):
                values["outdoor_temperature_c"] = round(float(out_temp), 2)

            out_hum = data.get(
                "outdoor_humidity_pct",
                data.get("humidity_out", data.get("humidity")),
            )
            if self._is_valid_humidity(out_hum):
                values["outdoor_humidity_pct"] = round(float(out_hum), 2)

        return values

    def map_telemetry(
        self,
        node_id: str,
        data: dict[str, Any],
        extra_values: Optional[dict[str, Any]] = None,
        ts_ms: Optional[int] = None,
    ) -> dict[str, list[dict[str, Any]]]:
        """Chuyển gói cảm biến nội bộ thành payload chuẩn v1/gateway/telemetry."""
        values = self.map_telemetry_values(node_id, data)
        if extra_values:
            values.update(extra_values)
        if not values:
            return {}
        return self.wrap_gateway_telemetry(node_id, values, ts_ms=ts_ms)

    def map_ai_result(self, ai_data: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        """Quy đổi AIResult sang (node_id, {'mold_risk': 'LOW' | 'MEDIUM' | 'HIGH'})."""
        node_id = str(ai_data.get("node_id") or ai_data.get("device_id") or "").strip()
        raw_risk = ai_data.get(
            "mold_risk_level",
            ai_data.get("mold_risk", ai_data.get("mold_risk_label", 0)),
        )
        if isinstance(raw_risk, int):
            if raw_risk <= 0:
                risk_str = "LOW"
            elif raw_risk == 1:
                risk_str = "MEDIUM"
            else:
                risk_str = "HIGH"
        else:
            normalized = str(raw_risk).strip().upper()
            if normalized in {"SAFE", "LOW", "0"}:
                risk_str = "LOW"
            elif normalized in {"WARNING", "MEDIUM", "1"}:
                risk_str = "MEDIUM"
            else:
                risk_str = "HIGH"
        return node_id, {"mold_risk": risk_str}

    def map_node_status(self, status: str) -> dict[str, Any]:
        """Chuẩn hóa trạng thái kết nối của từng node ('ONLINE' / 'OFFLINE')."""
        normalized = str(status).strip().upper()
        return {"node_status": "ONLINE" if normalized == "ONLINE" else "OFFLINE"}

    def parse_rpc_command(
        self, topic: str, raw_payload: dict[str, Any]
    ) -> Optional[dict[str, Any]]:
        """Bóc tách gói RPC từ CoreIoT (Gateway RPC hoặc Device RPC) thành lệnh sạch."""
        is_gateway_rpc = topic.strip() == GATEWAY_RPC_TOPIC.strip() or (
            "device" in raw_payload and isinstance(raw_payload.get("data"), dict)
        )

        if is_gateway_rpc:
            node_id = str(raw_payload.get("device") or "").strip()
            data = raw_payload.get("data") or {}
            if not isinstance(data, dict):
                return None
            request_id = data.get("id")
            method = str(data.get("method") or "").strip()
            params = data.get("params")
            if params is None:
                params = {}
        else:
            node_id = str(raw_payload.get("device") or "grain-01").strip()
            request_id = topic.rsplit("/", 1)[-1].strip()
            method = str(raw_payload.get("method") or "").strip()
            params = raw_payload.get("params", {})

        if not node_id or request_id is None or str(request_id).strip() == "" or not method:
            return None

        if method == "fan.set":
            has_duration = False
            if isinstance(params, dict):
                enabled = self._normalize_bool(params.get("enabled", False))
                has_duration = "duration_s" in params and params.get("duration_s") is not None
                default_dur = 120 if enabled else 0
                raw_dur = params.get("duration_s", default_dur)
                duration_s = int(raw_dur) if raw_dur is not None else default_dur
            else:
                enabled = self._normalize_bool(params)
                duration_s = 120 if enabled else 0

            return {
                "is_gateway_rpc": is_gateway_rpc,
                "request_id": request_id,
                "node_id": node_id,
                "method": "fan.set",
                "params": {
                    "enabled": enabled,
                    "duration_s": max(0, duration_s),
                    "has_duration": has_duration,
                },
            }

        if method == "mode.set":
            if isinstance(params, dict):
                manual = self._normalize_bool(params.get("manual", False))
                default_dur = 120 if manual else 0
                raw_dur = params.get("duration_s", default_dur)
                duration_s = int(raw_dur) if raw_dur is not None else default_dur
            else:
                manual = self._normalize_bool(params)
                duration_s = 120 if manual else 0

            return {
                "is_gateway_rpc": is_gateway_rpc,
                "request_id": request_id,
                "node_id": node_id,
                "method": "mode.set",
                "params": {
                    "manual": manual,
                    "duration_s": max(0, duration_s) if manual else 0,
                },
            }

        if method == "ota.start":
            p = params if isinstance(params, dict) else {"firmware_source": str(params)}
            target_node = str(p.get("target_node_id") or p.get("node_id") or node_id).strip()
            firmware_source = str(
                p.get("firmware_source")
                or p.get("url")
                or p.get("firmware_url")
                or p.get("path")
                or p.get("file_path")
                or p.get("source")
                or ""
            ).strip().strip('"').strip("'").strip()
            firmware_b64 = str(
                p.get("firmware_b64")
                or p.get("content_b64")
                or p.get("data_b64")
                or p.get("base64")
                or ""
            ).strip()
            filename = str(p.get("filename") or "coreiot_ota.bin").strip()

            return {
                "is_gateway_rpc": is_gateway_rpc,
                "request_id": request_id,
                "node_id": target_node or node_id,
                "method": "ota.start",
                "params": {
                    "target_node_id": target_node or node_id,
                    "firmware_source": firmware_source,
                    "firmware_b64": firmware_b64,
                    "filename": filename,
                },
            }

        return None

    def build_rpc_ack_packets(
        self,
        request_id: Any,
        parsed_cmd: dict[str, Any],
        success: bool,
        error: str = "",
        extra_values: Optional[dict[str, Any]] = None,
    ) -> list[tuple[str, dict[str, Any]]]:
        """Đóng gói phản hồi xác nhận RPC và gói telemetry đồng bộ trạng thái node."""
        node_id = str(parsed_cmd.get("node_id") or "").strip()
        is_gateway_rpc = bool(parsed_cmd.get("is_gateway_rpc", True))

        ack_data: dict[str, Any] = {"ok": bool(success)}
        if not success and error:
            ack_data["error"] = error

        if is_gateway_rpc:
            packets: list[tuple[str, dict[str, Any]]] = [
                (
                    GATEWAY_RPC_TOPIC,
                    {
                        "device": node_id,
                        "id": request_id,
                        "data": ack_data,
                    },
                )
            ]
        else:
            response_topic = f"{RPC_RESPONSE_PREFIX}/{request_id}"
            packets = [(response_topic, ack_data)]

        if success and node_id:
            telemetry_values: dict[str, Any] = {}
            if parsed_cmd.get("method") == "fan.set":
                telemetry_values["fan_status"] = bool(
                    parsed_cmd.get("params", {}).get("enabled", False)
                )
            if extra_values:
                telemetry_values.update(extra_values)

            if telemetry_values:
                packets.append(
                    (TELEMETRY_TOPIC, self.wrap_gateway_telemetry(node_id, telemetry_values))
                )

        return packets
