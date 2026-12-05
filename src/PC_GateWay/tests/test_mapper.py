from app.processing.mapper import Mapper
from app.models.telemetry import OutdoorTelemetry, GrainTelemetry


def test_outdoor_mapping():
    data = {
        "type": "telemetry",
        "node_id": "outdoor-01",
        "timestamp": "2026-12-02T03:00:00Z",
        "data": {
            "temperature_out": 32.0,
            "humidity_out": 70.5
        }
    }

    result = Mapper.map_telemetry(data)

    assert isinstance(result, OutdoorTelemetry)
    assert result.device_id == "outdoor-01"
    assert result.temperature_out == 32.0
    assert result.humidity_out == 70.5

    print("OUTDOOR MAPPING TEST: PASS")


def test_grain_mapping():
    data = {
        "type": "telemetry",
        "node_id": "grain-01",
        "timestamp": "2026-12-02T03:00:00Z",
        "data": {
            "temperature": 30.0,
            "humidity": 65.0,
            "temperature_object": 28.0,
            "air_quality": 60.0,
            "fan_status": "ON"
        }
    }

    result = Mapper.map_telemetry(data)

    assert isinstance(result, GrainTelemetry)
    assert result.device_id == "grain-01"
    assert result.temperature == 30.0
    assert result.humidity == 65.0
    assert result.temperature_object == 28.0
    assert result.air_quality == 60.0
    assert result.fan_status == "ON"

    print("GRAIN MAPPING TEST: PASS")


if __name__ == "__main__":
    test_outdoor_mapping()
    test_grain_mapping()
    print("\nALL MAPPING TESTS PASSED!")
