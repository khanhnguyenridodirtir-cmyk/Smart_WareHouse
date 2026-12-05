import threading
import time


class DataflowTraffic:
    """Trọng tài phân quyền điều khiển giữa Con người (RPC/Local) và AI."""

    def __init__(self, default_manual_hold_s: int = 120) -> None:
        self._default_manual_hold_s = default_manual_hold_s
        self._override_until: dict[str, float] = {}
        self._lock = threading.Lock()

    def request_manual_override(self, node_id: str, duration_s: int = 0) -> float:
        """
        Giữ quyền ưu tiên cho thao tác thủ công trong khoảng duration_s giây.
        Nếu người dùng bấm TẮT (duration_s <= 0), vẫn giữ khóa mặc định
        để AI không tự bật lại quạt ngay lập tức.
        """
        hold_seconds = duration_s if duration_s > 0 else self._default_manual_hold_s
        expire_at = time.monotonic() + hold_seconds
        with self._lock:
            self._override_until[node_id] = expire_at
        return expire_at

    def can_ai_control(self, node_id: str) -> bool:
        """Trả về True nếu đã hết thời gian giữ quyền thủ công và AI được phép can thiệp."""
        now = time.monotonic()
        with self._lock:
            expire_at = self._override_until.get(node_id)
            if expire_at is None:
                return True
            if now >= expire_at:
                del self._override_until[node_id]
                return True
            return False

    def clear_manual_override(self, node_id: str) -> None:
        """Hủy giữ quyền thủ công ngay lập tức để trả quyền về chế độ Auto."""
        with self._lock:
            self._override_until.pop(node_id, None)

    def get_remaining_seconds(self, node_id: str) -> float:
        """Trả về số giây còn lại của chế độ điều khiển thủ công."""
        now = time.monotonic()
        with self._lock:
            expire_at = self._override_until.get(node_id)
            if expire_at is None or now >= expire_at:
                return 0.0
            return round(expire_at - now, 1)