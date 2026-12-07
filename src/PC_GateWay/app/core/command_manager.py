import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from app.config.setting import RETRY_COMMAND_CONFIG
from app.models import (
    Command,
    CommandAck,
    ResponseStatus,
)

logger = logging.getLogger(__name__)


class CommandManager:
    """
    Manage outbound commands to ESP32 Gateway and correlate incoming ACKs.
    """

    def __init__(
        self,
        serial_client,
        command_repository=None,
        protocol_version: int = 1,
    ) -> None:
        self.serial_client = serial_client
        self.command_repository = command_repository
        self.protocol_version = protocol_version
        self._pending_commands: dict[str, Command] = {}
        self._retry_counts: dict[str, int] = {}

    def send_command(
        self,
        target_node_id: str,
        action: str,
        parameters: Optional[dict[str, Any]] = None,
        source: str = "gateway_local",
        ttl_seconds: Optional[int] = None,
    ) -> Optional[Command]:
        now = datetime.now(timezone.utc)
        ttl = (
            ttl_seconds
            if ttl_seconds is not None
            else RETRY_COMMAND_CONFIG.get("ttl_seconds", 10)
        )
        command_id = f"cmd-{now.strftime('%Y%m%d')}-{uuid.uuid4().hex[:10]}"

        command = Command(
            command_id=command_id,
            target_node_id=target_node_id,
            command_type=action,
            payload=parameters or {},
            source=source,
            created_at=now,
            expires_at=now + timedelta(seconds=ttl),
        )

        raw_json = command.to_packet(self.protocol_version)
        if not self.serial_client.send(raw_json):
            logger.error("Failed to transmit command %s via Serial", command_id)
            return None

        self._pending_commands[command_id] = command
        if self.command_repository is not None:
            self.command_repository.save_command(command)

        logger.info(
            "Command sent: id=%s, target=%s, action=%s",
            command_id,
            target_node_id,
            action,
        )
        return command

    def handle_ack(self, ack: CommandAck) -> None:
        command = self._pending_commands.pop(ack.command_id, None)
        self._retry_counts.pop(ack.command_id, None)

        if command is None:
            logger.warning(
                "Received ACK for unknown or expired command_id=%s",
                ack.command_id,
            )
            return

        if self.command_repository is not None:
            self.command_repository.save_ack(ack)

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

    def resend_command(self, command: Command, ttl_seconds: int = 10) -> bool:
        raw_json = command.to_packet(self.protocol_version)
        if not self.serial_client.send(raw_json):
            logger.error("Failed to re-transmit command %s via Serial", command.command_id)
            return False

        command.expires_at = datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)
        self._pending_commands[command.command_id] = command
        return True

    def process_timeouts(self, retry_config: dict[str, Any] = RETRY_COMMAND_CONFIG) -> list[Command]:
        if hasattr(self.serial_client, "is_connected") and not self.serial_client.is_connected():
            return []

        expired_commands = self.check_timeouts()
        permanently_failed: list[Command] = []

        is_retry_enabled = retry_config.get("enabled", False)
        max_retries = retry_config.get("max_retries", 3)
        ttl_seconds = retry_config.get("ttl_seconds", 10)

        for cmd in expired_commands:
            if not is_retry_enabled:
                self._retry_counts.pop(cmd.command_id, None)
                permanently_failed.append(cmd)
                continue

            current_retries = self._retry_counts.get(cmd.command_id, 0)
            if current_retries < max_retries:
                next_attempt = current_retries + 1
                logger.info(
                    "Retrying command %s to %s (attempt %d/%d)...",
                    cmd.command_id,
                    cmd.target_node_id,
                    next_attempt,
                    max_retries,
                )

                if self.resend_command(cmd, ttl_seconds=ttl_seconds):
                    self._retry_counts[cmd.command_id] = next_attempt
                else:
                    cmd.expires_at = datetime.now(timezone.utc) + timedelta(seconds=2)
                    self._pending_commands[cmd.command_id] = cmd
            else:
                logger.error(
                    "Command %s to %s FAILED permanently after %d retries",
                    cmd.command_id,
                    cmd.target_node_id,
                    max_retries,
                )
                self._retry_counts.pop(cmd.command_id, None)
                permanently_failed.append(cmd)

        for failed_cmd in permanently_failed:
            if self.command_repository is not None:
                self.command_repository.mark_timeout(failed_cmd.command_id)

        return permanently_failed

    def check_timeouts(self) -> list[Command]:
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