import json


class Decoder:
    """
    Decode raw JSON messages received from Serial.
    """

    @staticmethod
    def decode(raw_message: str) -> dict:
        if not isinstance(raw_message, str):
            raise TypeError("Input message must be a string")

        if not raw_message.strip():
            raise ValueError("Input message is empty")

        try:
            data = json.loads(raw_message)
        except json.JSONDecodeError as error:
            raise ValueError(f"Invalid JSON: {error}") from error

        if not isinstance(data, dict):
            raise ValueError("JSON root must be an object")

        return data