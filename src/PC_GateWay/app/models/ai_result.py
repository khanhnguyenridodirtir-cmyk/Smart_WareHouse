from dataclasses import asdict, dataclass
from typing import Any, Optional


@dataclass
class AIResult:
    node_id: str
    timestamp: str
    mold_risk_level: int          # 0: An toàn, 1: Cảnh báo, 2: Nguy hiểm
    mold_risk_label: str          # "SAFE" | "WARNING" | "DANGER"
    ssl_days: float               # Số ngày bảo quản an toàn còn lại
    emc: float                    # Độ ẩm cân bằng hạt (%)
    ah_in: float                  # Độ ẩm tuyệt đối trong kho (g/m3)
    ah_out: Optional[float]       # Độ ẩm tuyệt đối ngoài trời (g/m3)
    fan_recommended: bool         # Khuyến nghị bật quạt hay không
    reason: str                   # Lý do quyết định (hiển thị lên Dashboard)
    is_simulated: bool = False    # Đánh dấu dữ liệu đang ở chế độ giả lập

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_alert_params(self) -> dict[str, Any]:
        return {
            "level": self.mold_risk_label,
            "risk_level": self.mold_risk_level,
        }