from dataclasses import dataclass
from datetime import datetime
from pydantic import BaseModel, ConfigDict

@dataclass
class BaseTelemetry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_id: str
    timestamp: datetime
