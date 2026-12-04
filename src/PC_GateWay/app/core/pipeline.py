import logging
import sqlite3
# thư viện hổ trợ trình biên dịch cho kiểu dữ liệu 
# Union[A, B] có thể A hoặc B
# Optional là Union[A,None]
from typing import Any, Optional, Union

from pydantic import ValidationError

from app.models.response import CommandAck
from app.models.telemetry import GrainTelemetry, OutdoorTelemetry
from app.processing import (
    Decoder,
    Deduplicator,
    Mapper,
    Normalizer,
    Validator,
)

logger = logging.getLogger(__name__)

PipelineResult = Union[OutdoorTelemetry, GrainTelemetry, CommandAck, dict[str, Any]]


class Pipeline:
    """
    Orchestrate message processing from raw Serial JSON string
    to validated models, local storage, and downstream events.
    """

    def __init__(
        self,
        telemetry_repository,
        deduplicator: Optional[Deduplicator] = None,
        dispatcher=None,
        hooks=None,
    ):
        # Cho phép truyền từ ngoài vào để dễ viết Unit Test (Explicit Dependencies)
        self.telemetry_repository = telemetry_repository
        self.deduplicator = deduplicator or Deduplicator()
        self.dispatcher = dispatcher
        self.hooks = hooks

    def process(self, raw_message: str) -> Optional[PipelineResult]:
        if not raw_message:
            return None

        try:
            # 1. Decode
            decoded = Decoder.decode(raw_message)

            # 2. Validate
            validated = Validator.validate(decoded)

            # 3. Normalize
            normalized = Normalizer.normalize(validated)

            # 4. Deduplicate
            if self.deduplicator.is_duplicate(normalized):
                logger.debug(
                    "Duplicate message ignored: node=%s, seq=%s",
                    normalized.get("node_id"),
                    normalized.get("sequence"),
                )
                return None

            logger.debug("New message accepted: type=%s", normalized.get("type"))

            # 5. Route by message type
            message_type = normalized["type"]

            if message_type == "telemetry":
                return self._handle_telemetry(normalized)

            if message_type == "command_ack":
                return self._handle_command_ack(normalized)

            logger.warning("Unhandled message type: %s", message_type)
            return None

        except (ValueError, TypeError, ValidationError) as error:
            # Lỗi gói tin rác, sai schema, sai kiểu Pydantic -> bỏ qua gói, giữ pipeline chạy tiếp
            logger.warning("Invalid message dropped: %s", error)
            self._notify_error(raw_message, error)
            return None

        except (sqlite3.Error, RuntimeError) as error:
            # Lỗi thao tác SQLite hoặc DB chưa kết nối
            logger.error("Storage error while processing message: %s", error)
            self._notify_error(raw_message, error)
            return None

        except Exception as error:
            # Lỗi ngoài dự kiến: ghi đầy đủ traceback nhưng không làm sập vòng lặp Gateway
            logger.exception("Unexpected pipeline error: %s", error)
            self._notify_error(raw_message, error)
            return None

    def _handle_telemetry(
        self, normalized: dict[str, Any]
    ) -> Union[OutdoorTelemetry, GrainTelemetry]:
        telemetry = Mapper.map_telemetry(normalized)

        telemetry_id = self.telemetry_repository.save(
            telemetry,
            gateway_id=normalized.get("gateway_id"),
            sequence=normalized.get("sequence"),
        )

        logger.info(
            "Telemetry saved: id=%s, node=%s",
            telemetry_id,
            telemetry.device_id,
        )

        self._emit_event(
            "telemetry_received",
            {
                "telemetry_id": telemetry_id,
                "telemetry": telemetry,
                "gateway_id": normalized.get("gateway_id"),
                "sequence": normalized.get("sequence"),
            },
        )
        return telemetry

    def _handle_command_ack(
        self, normalized: dict[str, Any]
    ) -> Union[CommandAck, dict[str, Any]]:
        # Tự động dùng Mapper.map_command_ack khi bạn bổ sung vào mapper.py
        if hasattr(Mapper, "map_command_ack"):
            ack = Mapper.map_command_ack(normalized)
        else:
            ack = normalized

        logger.info(
            "Command ACK received: command_id=%s, status=%s",
            normalized.get("command_id"),
            normalized.get("status"),
        )

        self._emit_event("command_ack_received", ack)
        return ack
    # Hàm thông báo sự kiện diễn ra cho các thành phần khác biết 
    def _emit_event(self, event_name: str, payload: Any) -> None:
        # Cô lập lỗi của các module phía sau (AI, UI, Cloud) để không ảnh hưởng luồng lưu trữ
        try:
            if self.dispatcher is not None:
                self.dispatcher.dispatch(event_name, payload)

            if self.hooks is not None:
                self.hooks.trigger(event_name, payload)
        except Exception:
            logger.exception("Error while emitting event '%s'", event_name)

    def _notify_error(self, raw_message: str, error: Exception) -> None:
        try:
            if self.hooks is not None:
                self.hooks.trigger(
                    "pipeline_error",
                    {"raw_message": raw_message, "error": error},
                )
        except Exception:
            logger.exception("Error while triggering pipeline_error hook")