from pydantic import BaseModel
from typing import Any
from dataclasses import dataclass
from datetime import datetime
import json
class Command(BaseModel):
    command_id: str
    target_node_id: str
    command_type: str
    payload: dict[str, Any]
    source: str

    created_at: datetime
    expires_at: datetime

    def to_packet(self, protocol_version: int) -> str:
        """Đóng gói chuẩn JSON protocol gửi xuống ESP32."""
        packet = {
            "type": "command",
            "version": protocol_version,
            "command_id": self.command_id,
            "target_node_id": self.target_node_id,
            "action": self.command_type,
            "parameters": self.payload,
        }
        return json.dumps(packet, separators=(",", ":"))