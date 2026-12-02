from ..config.setting import PROTOCOL_VERSION


class Validator:
    """
    Validate decoded messages before further processing.
    """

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

    @staticmethod
    def validate(data: dict) -> dict:
        if not isinstance(data, dict):
            raise TypeError("Input data must be a dictionary")

        # 1. Check message type
        message_type = data.get("type")

        if message_type not in Validator.SUPPORTED_TYPES:
            raise ValueError(f"Unsupported message type: {message_type}")

        # 2. Check protocol version
        if data.get("version") != PROTOCOL_VERSION:
            raise ValueError("Unsupported protocol version")

        # 3. Check required fields
        required_fields = Validator.REQUIRED_FIELDS[message_type]

        missing_fields = required_fields - data.keys()

        if missing_fields:
            raise ValueError(
                f"Missing required fields: {', '.join(sorted(missing_fields))}"
            )

        # 4. Check common field types
        if not isinstance(data["timestamp"], str) or not data["timestamp"].strip():
            raise ValueError("timestamp must be a non-empty string")

        # 5. Check message-specific fields
        if message_type == "telemetry":
            if not isinstance(data["gateway_id"], str):
                raise ValueError("gateway_id must be a string")

            if not isinstance(data["node_id"], str):
                raise ValueError("node_id must be a string")

            if type(data["sequence"]) is not int or data["sequence"] < 0:
                raise ValueError("sequence must be a non-negative integer")

            if not isinstance(data["data"], dict):
                raise ValueError("data must be a dictionary")

        elif message_type == "command_ack":
            if not isinstance(data["command_id"], str):
                raise ValueError("command_id must be a string")

            if not isinstance(data["target_node_id"], str):
                raise ValueError("target_node_id must be a string")

            if not isinstance(data["status"], str):
                raise ValueError("status must be a string")

        return data
