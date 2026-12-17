import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.models import CommandAck, GrainTelemetry, OutdoorTelemetry
from app.processing import Decoder, Deduplicator, Mapper, Normalizer, Validator


class TestProcessingPipeline(unittest.TestCase):
    def test_decode_validate_normalize_telemetry(self):
        raw = (
            '{"type":"telemetry","version":1,"gateway_id":"gw-01","node_id":"outdoor-01",'
            '"sequence":10,"timestamp":"2026-12-02T10:00:00+07:00",'
            '"data":{"temperature_out":32.0,"humidity_out":70.5}}'
        )
        decoded = Decoder.decode(raw)
        validated = Validator.validate(decoded)
        normalized = Normalizer.normalize(validated)

        self.assertEqual(normalized["timestamp"], "2026-12-02T03:00:00Z")
        mapped = Mapper.map_telemetry(normalized)
        self.assertIsInstance(mapped, OutdoorTelemetry)
        self.assertEqual(mapped.device_id, "outdoor-01")
        self.assertEqual(mapped.temperature_out, 32.0)

    def test_decode_invalid_json_raises(self):
        with self.assertRaises(ValueError):
            Decoder.decode("{not-valid-json")

    def test_validate_missing_field_raises(self):
        with self.assertRaises(ValueError):
            Validator.validate({"type": "telemetry", "version": 1})

    def test_deduplicator_sequence_and_reboot_reset(self):
        dedup = Deduplicator()
        pkt1 = {"type": "telemetry", "node_id": "grain-01", "sequence": 5}
        pkt_dup = {"type": "telemetry", "node_id": "grain-01", "sequence": 5}
        pkt_next = {"type": "telemetry", "node_id": "grain-01", "sequence": 6}
        pkt_reboot = {"type": "telemetry", "node_id": "grain-01", "sequence": 1}

        self.assertFalse(dedup.is_duplicate(pkt1))
        self.assertTrue(dedup.is_duplicate(pkt_dup))
        self.assertFalse(dedup.is_duplicate(pkt_next))
        self.assertFalse(dedup.is_duplicate(pkt_reboot))
        self.assertFalse(dedup.is_duplicate({"type": "command_ack"}))

    def test_mapper_grain_and_command_ack(self):
        grain_dict = {
            "type": "telemetry",
            "node_id": "grain-01",
            "timestamp": "2026-12-17T10:00:00Z",
            "data": {
                "temperature": 29.5,
                "humidity": 65.0,
                "temperature_object": 30.2,
                "air_quality": 410.0,
                "fan_status": "OFF",
            },
        }
        grain_obj = Mapper.map_telemetry(grain_dict)
        self.assertIsInstance(grain_obj, GrainTelemetry)
        self.assertEqual(grain_obj.temperature_object, 30.2)

        ack_dict = {
            "type": "command_ack",
            "version": 1,
            "command_id": "cmd-001",
            "target_node_id": "grain-01",
            "status": "acknowledged",
            "timestamp": "2026-12-17T10:00:00Z",
        }
        ack_obj = Mapper.map_command_ack(ack_dict)
        self.assertIsInstance(ack_obj, CommandAck)
        self.assertEqual(ack_obj.command_id, "cmd-001")


if __name__ == "__main__":
    unittest.main()
