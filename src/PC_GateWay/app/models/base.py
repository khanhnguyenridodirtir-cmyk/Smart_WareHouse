from datetime import datetime
from pydantic import BaseModel, ConfigDict

SUPPORTED_TYPES = {
        "telemetry",
        "command_ack"
    }

REQUIRED_FIELDS = {
    "telemetry": {
        "gateway_id",
        "node_id",
        "sequence",
        "timestamp",
        "data"
    },
    "command_ack": {
        "command_id",
        "target_node_id",
        "status",
        "timestamp"
        }
    }

class BaseTelemetry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_id: str
    timestamp: datetime
