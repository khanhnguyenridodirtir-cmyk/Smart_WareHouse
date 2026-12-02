from enum import Enum
from pydantic import BaseModel, ConfigDict
from dataclasses import dataclass
from .base import BaseTelemetry


class FanStatus(str, Enum):
    ON = "ON"
    OFF = "OFF"

@dataclass
class OutdoorTelemetry(BaseTelemetry):
    temperature_out: float
    humidity_out: float

@dataclass
class GrainTelemetry(BaseTelemetry):
    temperature: float
    humidity: float
    temperature_object: float
    humidity_object: float
    fan_status: FanStatus