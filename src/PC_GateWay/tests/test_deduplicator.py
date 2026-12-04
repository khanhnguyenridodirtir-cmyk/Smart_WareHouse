
from app.processing.deduplicator import Deduplicator


def test_deduplicator():
    deduplicator = Deduplicator()

    # First message
    msg1 = {
        "type": "telemetry",
        "node_id": "outdoor-01",
        "sequence": 1
    }
    assert deduplicator.is_duplicate(msg1) is False

    # New message
    msg2 = {
        "type": "telemetry",
        "node_id": "outdoor-01",
        "sequence": 2
    }
    assert deduplicator.is_duplicate(msg2) is False

    # Duplicate message
    assert deduplicator.is_duplicate(msg2) is True

    # Outdated message
    msg3 = {
        "type": "telemetry",
        "node_id": "outdoor-01",
        "sequence": 1
    }
    assert deduplicator.is_duplicate(msg3) is True

    # Different node
    msg4 = {
        "type": "telemetry",
        "node_id": "grain-01",
        "sequence": 1
    }
    assert deduplicator.is_duplicate(msg4) is False

    print("DEDUPLICATOR TEST: PASS")


if __name__ == "__main__":
    test_deduplicator()
