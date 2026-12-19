"""Ánh xạ phần trăm sang PWM cho module PWM-to-0-10V bên ngoài."""
from __future__ import annotations
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class Pwm010VMapper:
    resolution_bits: int = 12
    converter_min_pct: float = 0.0
    converter_max_pct: float = 100.0

    def __post_init__(self) -> None:
        if not 1 <= self.resolution_bits <= 16:
            raise ValueError("resolution_bits phải thuộc [1,16]")
        if not (0 <= self.converter_min_pct < self.converter_max_pct <= 100):
            raise ValueError("Dải converter không hợp lệ")

    @property
    def max_duty(self) -> int:
        return (1 << self.resolution_bits) - 1

    def to_duty(self, brightness_pct: float) -> int:
        if not math.isfinite(brightness_pct) or not 0 <= brightness_pct <= 100:
            raise ValueError("brightness_pct phải thuộc [0,100]")
        scaled = min(self.converter_max_pct, max(self.converter_min_pct, brightness_pct))
        normalized = (scaled - self.converter_min_pct) / (self.converter_max_pct - self.converter_min_pct)
        return int(math.floor(normalized * self.max_duty + 0.5))

    @staticmethod
    def expected_analog_voltage(brightness_pct: float) -> float:
        if not math.isfinite(brightness_pct) or not 0 <= brightness_pct <= 100:
            raise ValueError("brightness_pct phải thuộc [0,100]")
        return brightness_pct / 10.0
