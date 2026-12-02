from datetime import datetime
from enum import Enum
from dataclasses import dataclass
from pydantic import BaseModel, ConfigDict


class ResponseStatus(str, Enum):
    ACKNOWLEDGED = "acknowledged"
    FAILED = "failed"


@dataclass
class CommandAck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    command_id: str
    target_node_id: str
    status: ResponseStatus
    timestamp: datetime
    message: str | None = None