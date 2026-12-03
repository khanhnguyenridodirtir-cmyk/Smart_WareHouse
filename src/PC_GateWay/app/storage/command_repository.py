import json
import logging
import sqlite3
from datetime import datetime, timezone
from typing import Any

from app.models import Command, CommandAck

logger = logging.getLogger(__name__)


class CommandRepository:
    """
    Persist outbound commands, incoming ACKs, and timeout states to SQLite.
    """

    def __init__(self, database) -> None:
        self.database = database

    def _get_connection(self) -> sqlite3.Connection:
        if self.database.connection is None:
            raise RuntimeError("Database is not connected")
        return self.database.connection

    def save_command(self, command: Command) -> None:
        connection = self._get_connection()
        now_iso = datetime.now(timezone.utc).isoformat()

        try:
            with connection:
                cursor = connection.cursor()
                cursor.execute(
                    """
                    INSERT OR IGNORE INTO nodes (node_id, node_type, location, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (command.target_node_id, "unknown", None, now_iso),
                )
                cursor.execute(
                    """
                    INSERT INTO commands (
                        command_id, target_node_id, command_type,
                        payload, source, status, created_at, expires_at
                    )
                    VALUES (?, ?, ?, ?, ?, 'sent', ?, ?)
                    """,
                    (
                        command.command_id,
                        command.target_node_id,
                        command.command_type,
                        json.dumps(command.payload, separators=(",", ":")),
                        command.source,
                        command.created_at.isoformat(),
                        command.expires_at.isoformat(),
                    ),
                )
        except sqlite3.Error as error:
            logger.error("Failed to save command %s: %s", command.command_id, error)
            raise

    def save_ack(self, ack: CommandAck) -> None:
        connection = self._get_connection()
        status_value = ack.status.value

        try:
            with connection:
                cursor = connection.cursor()
                cursor.execute(
                    """
                    INSERT OR REPLACE INTO command_acks (
                        command_id, status, timestamp, message
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        ack.command_id,
                        status_value,
                        ack.timestamp.isoformat(),
                        ack.message,
                    ),
                )
                cursor.execute(
                    """
                    UPDATE commands
                    SET status = ?
                    WHERE command_id = ?
                    """,
                    (status_value, ack.command_id),
                )
        except sqlite3.Error as error:
            logger.error("Failed to save ACK for %s: %s", ack.command_id, error)
            raise

    def mark_timeout(self, command_id: str) -> None:
        connection = self._get_connection()

        try:
            with connection:
                connection.execute(
                    """
                    UPDATE commands
                    SET status = 'timeout'
                    WHERE command_id = ?
                    """,
                    (command_id,),
                )
        except sqlite3.Error as error:
            logger.error("Failed to mark command %s as timeout: %s", command_id, error)
            raise

    def get_recent_commands(self, limit: int = 50) -> list[dict[str, Any]]:
        connection = self._get_connection()
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT c.*, a.timestamp AS ack_timestamp, a.message AS ack_message
            FROM commands c
            LEFT JOIN command_acks a ON c.command_id = a.command_id
            ORDER BY c.created_at DESC
            LIMIT ?
            """,
            (limit,),
        )
        columns = [desc[0] for desc in cursor.description]
        results = []
        for row in cursor.fetchall():
            item = dict(zip(columns, row))
            item["payload"] = json.loads(item["payload"])
            results.append(item)
        return results