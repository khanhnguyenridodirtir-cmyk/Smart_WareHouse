from app.processing import Decoder, Validator, Normalizer


def test_telemetry_processing():
    # 1. Raw JSON received from Serial
    raw_message = """
    {
        "type": "telemetry",
        "version": 1,
        "gateway_id": "gw-01",
        "node_id": "outdoor-01",
        "sequence": 12,
        "timestamp": "2026-12-02T10:00:00+07:00",
        "data": {
            "temperature_c": 32.0,
            "humidity_pct": 70.5
        }
    }
    """

    # 2. Decode JSON
    decoded = Decoder.decode(raw_message)
    assert isinstance(decoded, dict)

    # 3. Validate message
    validated = Validator.validate(decoded)
    assert validated["type"] == "telemetry"
    assert validated["version"] == 1
    assert validated["node_id"] == "outdoor-01"
    assert validated["sequence"] == 12

    # 4. Normalize message
    normalized = Normalizer.normalize(validated)

    assert normalized["timestamp"] == "2026-12-02T03:00:00Z"
    assert normalized["data"]["temperature_c"] == 32.0
    assert normalized["data"]["humidity_pct"] == 70.5

    print("TELEMETRY TEST: PASS")


def test_command_ack_processing():
    raw_message = """
    {
        "type": "command_ack",
        "version": 1,
        "command_id": "cmd-001",
        "target_node_id": "grain-01",
        "status": " ACKNOWLEDGED ",
        "timestamp": "2026-12-02T10:00:00+07:00"
    }
    """

    decoded = Decoder.decode(raw_message)
    validated = Validator.validate(decoded)
    normalized = Normalizer.normalize(validated)

    assert normalized["status"] == "acknowledged"
    assert normalized["timestamp"] == "2026-12-02T03:00:00Z"

    print("COMMAND ACK TEST: PASS")


if __name__ == "__main__":
    test_telemetry_processing()
    test_command_ack_processing()
    print("\nALL TESTS PASSED!")
