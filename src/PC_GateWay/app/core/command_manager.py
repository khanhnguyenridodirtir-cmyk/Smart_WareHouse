import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from app.models.command import Command
from app.models.response import CommandAck, ResponseStatus

logger = logging.getLogger(__name__)


class CommandManager:
    """
    Manage outbound commands to ESP32 Gateway and correlate incoming ACKs.
    """

    def __init__(self, serial_client, protocol_version: int = 1) -> None:
        self.serial_client = serial_client
        self.protocol_version = protocol_version
        self._pending_commands: dict[str, Command] = {}

    def send_command(
        self,
        target_node_id: str,
        action: str,
        parameters: Optional[dict[str, Any]] = None,
        source: str = "gateway_local",
        ttl_seconds: int = 10,
    ) -> Optional[Command]:
        now = datetime.now(timezone.utc)
        command_id = f"cmd-{now.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6]}"

        command = Command(
            command_id=command_id,
            target_node_id=target_node_id,
            command_type=action,
            payload=parameters or {},
            source=source,
            created_at=now,
            expires_at=now + timedelta(seconds=ttl_seconds),
        )

        # Đóng gói đúng chuẩn JSON protocol đã thống nhất với ESP32
        packet = {
            "type": "command",
            "version": self.protocol_version,
            "command_id": command.command_id,
            "target_node_id": command.target_node_id,
            "action": command.command_type,
            "parameters": command.payload,
        }

        raw_json = json.dumps(packet, separators=(",", ":"))
        if not self.serial_client.send(raw_json):
            logger.error("Failed to transmit command %s via Serial", command_id)
            return None

        self._pending_commands[command_id] = command
        logger.info(
            "Command sent: id=%s, target=%s, action=%s",
            command_id,
            target_node_id,
            action,
        )
        return command

    def handle_ack(self, ack: CommandAck) -> None:
        command = self._pending_commands.pop(ack.command_id, None)
        if command is None:
            logger.warning(
                "Received ACK for unknown or expired command_id=%s",
                ack.command_id,
            )
            return

        if ack.status == ResponseStatus.ACKNOWLEDGED:
            logger.info(
                "Command %s COMPLETED on %s (%s)",
                ack.command_id,
                ack.target_node_id,
                ack.message or "OK",
            )
        else:
            logger.error(
                "Command %s FAILED on %s: %s",
                ack.command_id,
                ack.target_node_id,
                ack.message or "Unknown error",
            )

    def check_timeouts(self) -> list[Command]:
        """Gọi định kỳ trong vòng lặp chính để phát hiện lệnh quá hạn chưa có ACK."""
        now = datetime.now(timezone.utc)
        expired: list[Command] = []

        for cmd_id, cmd in list(self._pending_commands.items()):
            if now > cmd.expires_at:
                expired.append(self._pending_commands.pop(cmd_id))
                logger.warning(
                    "Command %s to %s TIMED OUT",
                    cmd.command_id,
                    cmd.target_node_id,
                )
        return expired