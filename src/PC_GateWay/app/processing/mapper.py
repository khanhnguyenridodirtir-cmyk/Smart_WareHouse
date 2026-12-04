from datetime import datetime
from typing import Any, Union
from app.models import (
    OutdoorTelemetry, 
    GrainTelemetry,
    grain_fields_schema,
    outside_fields_schema,
    CommandAck
)


class Mapper:
    """
    Map validated telemetry dictionaries to Python models.
    """

    @staticmethod
    def map_telemetry(data: dict):
        if not isinstance(data, dict):
            raise TypeError("Input data must be a dictionary")

        if data.get("type") != "telemetry":
            raise ValueError("Message type must be telemetry")

        node_id = data["node_id"]
        timestamp = datetime.fromisoformat(
            data["timestamp"].replace("Z", "+00:00")
        )

        sensor_data = data["data"]

        # Outdoor sensor
        if outside_fields_schema.issubset(sensor_data):
            return OutdoorTelemetry(
                device_id=node_id,
                timestamp=timestamp,
                temperature_out=sensor_data["temperature_out"],
                humidity_out=sensor_data["humidity_out"]
            )

      
        if grain_fields_schema.issubset(sensor_data):
            return GrainTelemetry(
                device_id=node_id,
                timestamp=timestamp,
                temperature=sensor_data["temperature"],
                humidity=sensor_data["humidity"],
                temperature_object=sensor_data["temperature_object"],
                air_quality=sensor_data["air_quality"],
                fan_status=sensor_data["fan_status"]
            )

        raise ValueError("Unknown telemetry data structure")
    @staticmethod
    def map_command_ack(data: dict[str, Any]) -> CommandAck:
        if not isinstance(data, dict):
            raise TypeError("Input data must be a dictionary")

        if data.get("type") != "command_ack":
            raise ValueError("Message type must be command_ack")

        timestamp = datetime.fromisoformat(
            data["timestamp"].replace("Z", "+00:00")
        )

        return CommandAck(
            command_id=data["command_id"],
            target_node_id=data["target_node_id"],
            status=data["status"],
            timestamp=timestamp,
            message=data.get("message"),
        )