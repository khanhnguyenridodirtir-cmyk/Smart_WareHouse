import logging
import time
from typing import Any, Optional

from app.ai.feature_extractor import calc_absolute_humidity, calc_paddy_emc
from app.ai.predictor import MoldPredictor
from app.ai.state_cache import StateCache
from app.models.ai_result import AIResult
from app.core import DataflowTraffic
logger = logging.getLogger(__name__)

RISK_LABELS = {0: "SAFE", 1: "WARNING", 2: "DANGER"}


class AIController:
    """
    Kết hợp dự đoán AI + dữ liệu ngoài trời + HealthMonitor
    để ra quyết định điều khiển quạt thông gió an toàn.
    """

    def __init__(
        self,
        command_manager,
        health_monitor=None,
        dispatcher=None,
        ah_margin: float = 1.5,
        fan_cooldown_s: int = 10,
        dataflow_traffic: Optional[DataflowTraffic] = None,
    ) -> None:
        self.command_manager = command_manager
        self.health_monitor = health_monitor
        self.dispatcher = dispatcher
        self.ah_margin = ah_margin
        self.fan_cooldown_s = fan_cooldown_s

        self.cache = StateCache()
        self.predictor = MoldPredictor()
        self.latest_results: dict[str, AIResult] = {}
        self._last_fan_cmd_time: dict[str, float] = {}
        self._last_alert_level: Optional[str] = None
        self._dataflow_traffic=dataflow_traffic

    def set_simulation(self, node_id: str, override_data: Optional[dict[str, Any]]) -> Optional[AIResult]:
        """Hàm gọi từ nút giả lập trên Dashboard để ép kịch bản ngay lập tức."""
        self.cache.set_simulation(node_id, override_data)
        logger.warning(
            "Simulation mode for %s -> %s",
            node_id,
            "ENABLED" if override_data else "DISABLED",
        )
        return self.evaluate_node(node_id)

    def on_telemetry(self, event: dict[str, Any]) -> None:
        telemetry = event.get("telemetry")
        if telemetry is None:
            return

        node_id = telemetry.device_id
        if hasattr(telemetry, "model_dump"):
            payload_data = telemetry.model_dump(mode="json")
        elif hasattr(telemetry, "dict"):
            payload_data = telemetry.dict()
        else:
            payload_data = vars(telemetry)

        self.cache.update(node_id, str(telemetry.timestamp), payload_data)

        if not node_id.startswith("outdoor"):
            self.evaluate_node(node_id, timestamp=str(telemetry.timestamp))

    def evaluate_node(self, node_id: str, timestamp: str = "") -> Optional[AIResult]:
        grain = self.cache.get_grain_state(node_id)
        if grain is None:
            return None

        temp_air = float(grain.get("temperature", 30.0))
        rh_in = float(grain.get("humidity", 50.0))
        temp_obj = float(grain.get("temperature_object", temp_air))
        air_q = float(grain.get("air_quality", 300.0))
        fan_raw = grain.get("fan_status", "OFF")
        fan_is_on = str(getattr(fan_raw, "value", fan_raw)).strip().upper() == "ON"
        temp_rate = self.cache.get_temp_rate_per_min(node_id)

        risk_level, ssl_days = self.predictor.predict(temp_air, rh_in, temp_obj, air_q, temp_rate)

        # Lớp bảo vệ vật lý (Safety Guard) bắt lỗi quá nhiệt ngoài vùng huấn luyện của model

        overheat_note = ""
        if temp_air >= 40.0 or temp_obj >= 40.0:
            risk_level = max(risk_level, 2)
            ssl_days = min(ssl_days, 3.0)
            overheat_note = f"QUÁ NHIỆT nghiêm trọng ({temp_air}°C / hạt {temp_obj}°C)! "
        elif temp_air > 35.0 or temp_obj > 35.0:
            risk_level = max(risk_level, 1)
            ssl_days = min(ssl_days, 14.0)
            overheat_note = f"Cảnh báo nhiệt độ cao ({temp_air}°C / hạt {temp_obj}°C). "
        emc = calc_paddy_emc(temp_air, rh_in)
        ah_in = round(calc_absolute_humidity(temp_air, rh_in), 2)

        outdoor = self.cache.get_outdoor_state()
        ah_out: Optional[float] = None
        temp_out: Optional[float] = None
        if outdoor is not None:
            temp_out=float(outdoor["temperature_out"])
            ah_out = round(
                calc_absolute_humidity(
                    float(outdoor["temperature_out"]),
                    float(outdoor["humidity_out"]),
                ),
                2,
            )

        fan_rec, reason = self._decide_fan(
            risk_level, ah_in, ah_out, temp_air, temp_obj, temp_out
        )
        if overheat_note:
            reason = overheat_note + reason
        result = AIResult(
            node_id=node_id,
            timestamp=timestamp,
            mold_risk_level=risk_level,
            mold_risk_label=RISK_LABELS[risk_level],
            ssl_days=ssl_days,
            emc=emc,
            ah_in=ah_in,
            ah_out=ah_out,
            fan_recommended=fan_rec,
            reason=reason,
            is_simulated=self.cache.is_simulated(node_id),
        )
        self.latest_results[node_id] = result

        self._apply_fan_control(node_id, fan_rec, fan_is_on, reason)
        self._sync_gateway_alert()

        if self.dispatcher is not None:
            self.dispatcher.dispatch("ai_evaluated", {"result": result})

        return result

    def _decide_fan(
        self,
        risk_level: int,
        ah_in: float,
        ah_out: Optional[float],
        temp_air: float = 30.0,
        temp_obj: float = 30.0,
        temp_out: Optional[float] = None,
    ) -> tuple[bool, str]:
        is_overheat = temp_air >= 38.0 or temp_obj >= 38.0
        is_critical_heat = temp_air >= 40.0 or temp_obj >= 40.0

        # Ưu tiên xả nhiệt khẩn cấp khi kho quá nóng (vượt qua khóa độ ẩm)
        if is_overheat:
            if temp_out is not None and temp_out < (temp_air - 3.0):
                return True, f"Quá nhiệt ({temp_air}°C) & ngoài trời mát hơn ({temp_out}°C) -> Bật quạt xả nhiệt khẩn cấp"
            if is_critical_heat and temp_out is None:
                return True, f"Quá nhiệt nghiêm trọng ({temp_air}°C, mất outdoor-01) -> Bật quạt thông gió khẩn cấp"

        if risk_level == 0:
            return False, "Điều kiện kho an toàn, không cần thông gió"

        if self.health_monitor and not self.health_monitor.is_node_online("outdoor-01"):
            return False, "Cảnh báo mốc nhưng khóa quạt do mất kết nối outdoor-01"

        if ah_out is None:
            return False, "Cảnh báo mốc nhưng chưa có dữ liệu không khí ngoài trời"

        if ah_out < (ah_in - self.ah_margin):
            return True, f"Nguy cơ mốc (Mức {risk_level}) & ngoài trời khô hơn ({ah_out} < {ah_in} g/m3) -> Bật quạt"

        return False, f"Nguy cơ mốc (Mức {risk_level}) nhưng ngoài trời ẩm hơn ({ah_out} >= {ah_in} g/m3) -> Khóa quạt tránh hút ẩm"

    def _apply_fan_control(
        self, node_id: str, fan_rec: bool, fan_is_on: bool, reason: str
    ) -> None:
        if fan_rec == fan_is_on:
            return
        if self._dataflow_traffic is not None and not self._dataflow_traffic.can_ai_control(node_id):
            return  # Đang trong thời gian giữ quyền thủ công từ người dùng
        now = time.monotonic()
        if now - self._last_fan_cmd_time.get(node_id, 0.0) < self.fan_cooldown_s:
            return

        action = "fan.on" if fan_rec else "fan.off"
        cmd = self.command_manager.send_command(
            target_node_id=node_id,
            action="fan.set",
            parameters={
                "enabled": fan_rec,
                "duration_s": 0,
                "reason": reason,
            },
        )
        if cmd is not None:
            self._last_fan_cmd_time[node_id] = now

    def _sync_gateway_alert(self) -> None:
        """Đồng bộ mức cảnh báo cao nhất của các kho xuống đèn/còi AlertIndicator trên EspNow_node."""
        if not self.latest_results or self.command_manager is None:
            return
        max_level = max(r.mold_risk_level for r in self.latest_results.values())
        level_map = {0: "safe", 1: "warning", 2: "danger"}
        level_str = level_map.get(max_level, "safe")
        if level_str == self._last_alert_level:
            return

        cmd = self.command_manager.send_command(
            target_node_id="gw-01",
            action="alert.set",
            parameters={"level": level_str},
            source="ai_alert",
        )
        if cmd is not None:
            self._last_alert_level = level_str