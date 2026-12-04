
from datetime import datetime, timezone


class Normalizer:
    """
    Normalize validated messages before further processing.
    """

    @staticmethod
    def normalize(data: dict) -> dict:
        if not isinstance(data, dict):
            raise TypeError("Input data must be a dictionary")

        normalized = data.copy()

        # 1. Normalize timestamp to UTC ISO 8601
        try:
            timestamp = datetime.fromisoformat(
                normalized["timestamp"].replace("Z", "+00:00")
            )

            if timestamp.tzinfo is None:
                raise ValueError("Timestamp must include timezone information")

            normalized["timestamp"] = (
                timestamp.astimezone(timezone.utc)
                .isoformat()
                .replace("+00:00", "Z")
            )

        except (ValueError, TypeError, KeyError) as error:
            raise ValueError(f"Invalid timestamp: {error}") from error

        # 2. Normalize telemetry data
        if normalized["type"] == "telemetry":
            sensor_data = normalized["data"].copy()

            for key, value in sensor_data.items():
                if isinstance(value, str):
                    sensor_data[key] = value.strip()

            normalized["data"] = sensor_data

        # 3. Normalize command ACK status
        elif normalized["type"] == "command_ack":
            normalized["status"] = normalized["status"].strip().lower()

        return normalized
