
class Deduplicator:
    """
    Detect duplicated or outdated telemetry messages.
    """

    def __init__(self):
        # Store the latest sequence number of each node
        self.last_sequences = {}

    def is_duplicate(self, data: dict) -> bool:
        #B1 : check - validate đầu vào
        #B1.1 : Check có phải kiểu dictinary - định dạng lọc ra từ state pipeline trước
        if not isinstance(data, dict):
            raise TypeError("Input data must be a dictionary")
        #B1.2 : Check các kiểu gửi nhiều lần trong đó có telemetry
        if data.get("type") != "telemetry":
            return False
        #B1.3 Check nodeId, và số lần gửi sequence có tồn tại và hợp lệ không 
        node_id = data.get("node_id")
        sequence = data.get("sequence")

        if not node_id:
            raise ValueError("Missing node_id")

        if type(sequence) is not int or sequence < 0:
            raise ValueError("Invalid sequence")

        #B2  : Check Gói tin có trùng ko
        #B2.1: Lấy lần cuối cùng lưu trong lịch sử để kiểm tra gói tin này có bị trùng không
        last_sequence = self.last_sequences.get(node_id)

        #B2.1 Check có tồn lại lịch sử không, nếu ko thêm vào bằng cái mới nhất 
        if last_sequence is None:
            self.last_sequences[node_id] = sequence
            return False
        
       # B2.2: Ưu tiên kiểm tra ESP32 vừa reboot / OTA xong (sequence quay về 0 hoặc 1)
        if sequence <= 1 and last_sequence > 1:
            self.last_sequences[node_id] = sequence
            return False

        # B2.3: Gói tin trùng lặp hoặc đến trễ
        if sequence <= last_sequence:
            return True

        # B2.4: Gói tin mới hợp lệ -> cập nhật sequence mới nhất
        self.last_sequences[node_id] = sequence
        return False