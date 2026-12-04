from enum import Enum
from pydantic import BaseModel, ConfigDict
from .base import BaseTelemetry


class FanStatus(str, Enum):
    ON = "ON"
    OFF = "OFF"


class OutdoorTelemetry(BaseTelemetry):
    temperature_out: float
    humidity_out: float


class GrainTelemetry(BaseTelemetry):
    temperature: float
    humidity: float
    temperature_object: float
    air_quality: float
    fan_status: FanStatus

grain_fields_schema = {
    "temperature",
    "humidity",
    "temperature_object",
    "air_quality",
    "fan_status"
}
outside_fields_schema={
    "temperature_out", 
    "humidity_out"
}
