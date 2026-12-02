from pydantic import BaseModel
from typing import Any
from dataclasses import dataclass
from datetime import datetime

@dataclass
class Command(BaseModel):
    command_id: str
    target_node_id: str
    command_type: str
    payload: dict[str, Any]
    source: str

    created_at: datetime
    expires_at: datetime