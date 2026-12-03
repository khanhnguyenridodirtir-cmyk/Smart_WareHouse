import logging
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

logger = logging.getLogger(__name__)


class HealthMonitor:
    """
    Monitor node liveness (online/offline) based on incoming telemetry
    and persist offline/recovery alerts to SQLite.
    """

    def __init__(
        self,
        database,
        expected_nodes: Optional[list[str]] = None,
        offline_timeout_s: int = 15,
        dispatcher=None,
    ) -> None:
        self.database = database
        self.offline_timeout_s = offline_timeout_s
        self.dispatcher = dispatcher

        now = datetime.now(timezone.utc)
        self._expected_nodes: set[str] = set(expected_nodes or ["outdoor-01", "grain-01"])
        # Khởi tạo mốc thời gian ban đầu để phát hiện cả trường hợp node chết ngay từ lúc bật Gateway
        self._last_seen: dict[str, datetime] = {node_id: now for node_id in self._expected_nodes}
        self._online_status: dict[str, bool] = {node_id: True for node_id in self._expected_nodes}

    def on_telemetry(self, event: dict[str, Any]) -> None:
        """
        Callback đăng ký vào Dispatcher cho sự kiện 'telemetry_received'.
        """
        telemetry = event.get("telemetry")
        if telemetry is None:
            return

        node_id = telemetry.device_id
        now = datetime.now(timezone.utc)

        self._expected_nodes.add(node_id)
        self._last_seen[node_id] = now

        # Nếu node trước đó đang OFFLINE -> ghi nhận khôi phục kết nối
        if not self._online_status.get(node_id, True):
            self._online_status[node_id] = True
            logger.info("Node %s is back ONLINE", node_id)
            self._resolve_offline_alerts(node_id, now)
            self._emit_status_change(node_id, online=True, timestamp=now)

    def check_nodes(self) -> list[str]:
        """
        Gọi định kỳ trong vòng lặp chính của main.py.
        Trả về danh sách các node vừa chuyển sang trạng thái OFFLINE.
        """
        now = datetime.now(timezone.utc)
        threshold = timedelta(seconds=self.offline_timeout_s)
        newly_offline: list[str] = []

        for node_id in list(self._expected_nodes):
            last_time = self._last_seen.get(node_id)
            if last_time is None:
                continue

            if (now - last_time) > threshold and self._online_status.get(node_id, True):
                self._online_status[node_id] = False
                newly_offline.append(node_id)

                msg = f"Node {node_id} lost connection (no telemetry for > {self.offline_timeout_s}s)"
                logger.warning(msg)
                self._save_alert(node_id, severity="warning", message=msg, timestamp=now)
                self._emit_status_change(node_id, online=False, timestamp=now)

        return newly_offline

    def is_node_online(self, node_id: str) -> bool:
        return self._online_status.get(node_id, False)

    def get_all_statuses(self) -> dict[str, bool]:
        return dict(self._online_status)

    def _save_alert(
        self,
        node_id: str,
        severity: str,
        message: str,
        timestamp: datetime,
    ) -> None:
        connection = self.database.connection
        if connection is None:
            return

        ts_iso = timestamp.isoformat()
        try:
            with connection:
                cursor = connection.cursor()
                cursor.execute(
                    """
                    INSERT OR IGNORE INTO nodes (node_id, node_type, location, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (node_id, "unknown", None, ts_iso),
                )
                cursor.execute(
                    """
                    INSERT INTO alerts (node_id, severity, message, timestamp, resolved)
                    VALUES (?, ?, ?, ?, 0)
                    """,
                    (node_id, severity, message, ts_iso),
                )
        except sqlite3.Error as error:
            logger.error("Failed to save offline alert for %s: %s", node_id, error)

    def _resolve_offline_alerts(self, node_id: str, timestamp: datetime) -> None:
        connection = self.database.connection
        if connection is None:
            return

        try:
            with connection:
                connection.execute(
                    """
                    UPDATE alerts
                    SET resolved = 1
                    WHERE node_id = ? AND resolved = 0
                    """,
                    (node_id,),
                )
        except sqlite3.Error as error:
            logger.error("Failed to resolve alerts for %s: %s", node_id, error)

    def _emit_status_change(self, node_id: str, online: bool, timestamp: datetime) -> None:
        if self.dispatcher is not None:
            self.dispatcher.dispatch(
                "node_status_changed",
                {
                    "node_id": node_id,
                    "online": online,
                    "timestamp": timestamp.isoformat(),
                },
            )