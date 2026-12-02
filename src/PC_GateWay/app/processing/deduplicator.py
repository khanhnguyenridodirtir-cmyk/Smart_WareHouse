
class Deduplicator:
    """
    Detect duplicated or outdated telemetry messages.
    """

    def __init__(self):
        # Store the latest sequence number of each node
        self.last_sequences = {}

    def is_duplicate(self, data: dict) -> bool:
        if not isinstance(data, dict):
            raise TypeError("Input data must be a dictionary")

        if data.get("type") != "telemetry":
            return False

        node_id = data.get("node_id")
        sequence = data.get("sequence")

        if not node_id:
            raise ValueError("Missing node_id")

        if type(sequence) is not int or sequence < 0:
            raise ValueError("Invalid sequence")

        last_sequence = self.last_sequences.get(node_id)

        # First message from this node
        if last_sequence is None:
            self.last_sequences[node_id] = sequence
            return False

        # Duplicate or outdated message
        if sequence <= last_sequence:
            return True

        # New message
        self.last_sequences[node_id] = sequence
        return False
