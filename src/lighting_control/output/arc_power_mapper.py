"""Ánh xạ mức sáng phần trăm sang DALI Arc Power Level theo đường cong log."""
from __future__ import annotations

from dataclasses import dataclass
import math


@dataclass(frozen=True)
class DaliDeviceRange:
    """Giới hạn mức sáng cấu hình theo từng LED control gear.

    min_level là physical minimum đã được xác nhận từ datasheet/commissioning,
    không nhất thiết bằng mức tối thiểu tiêu chuẩn 1.
    """
    min_level: int = 1
    max_level: int = 254

    def __post_init__(self) -> None:
        if not 1 <= self.min_level <= 254:
            raise ValueError("min_level phải thuộc [1, 254]")
        if not self.min_level <= self.max_level <= 254:
            raise ValueError("max_level phải thuộc [min_level, 254]")


class DaliLogarithmicArcPowerMapper:
    """Map % quang thông mục tiêu sang DALI arc power 0..254.

    IEC 62386-102 dùng level 0 cho OFF, 1..254 cho dimming và 255 là MASK.
    Đường cong danh định có thể biểu diễn gần đúng bằng:
        X(n) = 10 ** ((n - 1) / (253 / 3) - 1) [%]
    Trong đó n là arc power level 1..254 và X là output level danh định.

    Bộ ánh xạ dùng hàm nghịch đảo. Driver cụ thể có physical minimum riêng;
    vì vậy kết quả được kẹp theo DaliDeviceRange đã cấu hình.
    """

    MIN_ARC_LEVEL = 1
    MAX_ARC_LEVEL = 254

    def map_percent(self, brightness_pct: float,
                    device_range: DaliDeviceRange = DaliDeviceRange()) -> int:
        if not math.isfinite(brightness_pct) or not 0.0 <= brightness_pct <= 100.0:
            raise ValueError("brightness_pct phải là số hữu hạn trong [0, 100]")
        if brightness_pct == 0.0:
            return 0
        # Đường cong DALI danh định bắt đầu tại 0.1%; giá trị dương thấp hơn
        # được đưa về physical minimum của driver thay vì tạo Arc Power 0.
        bounded_pct = max(0.1, min(100.0, brightness_pct))
        level = 1.0 + (253.0 / 3.0) * (math.log10(bounded_pct) + 1.0)
        arc = int(math.floor(level + 0.5))
        return max(device_range.min_level, min(device_range.max_level, arc))

    def __call__(self, brightness_pct: float, device) -> int:
        """Tương thích trực tiếp với DaliDimmingController.arc_power_mapper."""
        device_range = DaliDeviceRange(
            min_level=int(getattr(device, "min_level", 1)),
            max_level=int(getattr(device, "max_level", 254)),
        )
        return self.map_percent(brightness_pct, device_range)

    @staticmethod
    def nominal_output_pct(arc_power_level: int) -> float:
        if not 0 <= arc_power_level <= 254:
            raise ValueError("Arc Power Level phải thuộc [0, 254]; 255 là MASK")
        if arc_power_level == 0:
            return 0.0
        return 10.0 ** (((arc_power_level - 1) / (253.0 / 3.0)) - 1.0)
