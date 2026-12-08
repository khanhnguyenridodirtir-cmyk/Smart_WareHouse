import json
import logging
from typing import Any, Callable, Optional
import paho.mqtt.client as mqtt
from app.config import GATEWAY_RPC_TOPIC, RPC_REQUEST_TOPIC

logger = logging.getLogger(__name__)


class CloudCoreIoT:
    """Lớp vận chuyển MQTT thuần túy giữa PC Gateway và server CoreIoT."""

    def __init__(
        self,
        access_token: str,
        hostname: str = "app.coreiot.io",
        port: int = 1883,
        on_message_callback: Optional[Callable[[str, dict[str, Any]], None]] = None,
        on_connect_callback: Optional[Callable[[], None]] = None,
    ) -> None:
        self.access_token = access_token
        self.hostname = hostname
        self.port = port
        self._is_connected = False
        self._on_message_callback = on_message_callback
        self._on_connect_callback = on_connect_callback

        self._client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self._client.username_pw_set(self.access_token)
        self._client.reconnect_delay_set(min_delay=2, max_delay=30)
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message
        self._client.on_log = self._on_log

    def set_message_callback(
        self, callback: Optional[Callable[[str, dict[str, Any]], None]]
    ) -> None:
        self._on_message_callback = callback

    def set_connect_callback(self, callback: Optional[Callable[[], None]]) -> None:
        self._on_connect_callback = callback

    def connect(self) -> bool:
        try:
            self._client.connect_async(self.hostname, self.port, keepalive=60)
            self._client.loop_start()
            return True
        except Exception as exc:
            logger.error("[CloudCoreIoT] Lỗi kết nối tới %s:%s - %s", self.hostname, self.port, exc)
            self._is_connected = False
            return False

    def disconnect(self) -> bool:
        try:
            self._client.loop_stop()
            self._client.disconnect()
            self._is_connected = False
            return True
        except Exception as exc:
            logger.error("[CloudCoreIoT] Lỗi khi ngắt kết nối: %s", exc)
            return False

    def is_connected(self) -> bool:
        return self._is_connected

    def publish(self, topic: str, payload: dict[str, Any]) -> bool:
        if not self._is_connected:
            logger.warning("[CloudCoreIoT] Bỏ qua gói tin do chưa kết nối MQTT (topic=%s)", topic)
            return False
        try:
            raw = json.dumps(payload, ensure_ascii=False)
            info = self._client.publish(topic, raw, qos=1)
            return info.rc == mqtt.MQTT_ERR_SUCCESS
        except Exception as exc:
            logger.error("[CloudCoreIoT] Lỗi publish tới %s: %s", topic, exc)
            return False

    def _on_log(self, client, userdata, level, buf) -> None:
        logger.debug("[MQTT-WIRE] %s", buf)

    def _on_connect(self, client, userdata, flags, reason_code, properties=None) -> None:
        if reason_code == 0 or str(reason_code) == "Success":
            self._is_connected = True
            topics = [
                t.strip()
                for t in (GATEWAY_RPC_TOPIC, RPC_REQUEST_TOPIC)
                if t and t.strip()
            ]
            for topic in topics:
                client.subscribe(topic, qos=1)
                logger.info("[CloudCoreIoT] Đã kết nối và subscribe %r", topic)

            if self._on_connect_callback:
                try:
                    self._on_connect_callback()
                except Exception as exc:
                    logger.error("[CloudCoreIoT] Lỗi trong on_connect_callback: %s", exc)
        else:
            self._is_connected = False
            logger.warning("[CloudCoreIoT] Kết nối bị từ chối, mã lỗi: %s", reason_code)

    def _on_message(self, client, userdata, msg) -> None:
        logger.info(
            "[CloudCoreIoT] Nhận tin từ %s: %s",
            msg.topic,
            msg.payload.decode("utf-8", errors="replace"),
        )
        if not self._on_message_callback:
            return
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
            if isinstance(payload, dict):
                self._on_message_callback(msg.topic, payload)
        except Exception as exc:
            logger.error("[CloudCoreIoT] Gói tin nhận từ %s không hợp lệ: %s", msg.topic, exc)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties=None) -> None:
        self._is_connected = False
        logger.warning("[CloudCoreIoT] Mất kết nối CoreIoT (code=%s), tự động thử nối lại...", reason_code)
