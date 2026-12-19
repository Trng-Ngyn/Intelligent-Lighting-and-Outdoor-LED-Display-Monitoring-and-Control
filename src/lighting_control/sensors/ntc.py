"""Chuyển ADC của mạch phân áp NTC sang nhiệt độ bằng phương trình Beta."""
from __future__ import annotations
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class NtcConfig:
    adc_max: int = 4095
    v_ref: float = 3.3
    fixed_resistor_ohm: float = 10_000.0
    ntc_r25_ohm: float = 10_000.0
    beta_kelvin: float = 3950.0
    t25_kelvin: float = 298.15
    # Topology mặc định: 3V3 -> R_FIXED -> ADC -> NTC -> GND.
    ntc_to_ground: bool = True

    def __post_init__(self) -> None:
        if self.adc_max <= 0 or self.v_ref <= 0 or self.fixed_resistor_ohm <= 0:
            raise ValueError("Thông số ADC/phân áp không hợp lệ")
        if self.ntc_r25_ohm <= 0 or self.beta_kelvin <= 0 or self.t25_kelvin <= 0:
            raise ValueError("Thông số NTC không hợp lệ")


def adc_to_temperature_c(raw_adc: int, config: NtcConfig = NtcConfig()) -> float:
    if not 0 < raw_adc < config.adc_max:
        raise ValueError("ADC sát rail hoặc ngoài dải; xem như cảm biến lỗi/đứt dây")
    ratio = raw_adc / config.adc_max
    if config.ntc_to_ground:
        resistance = config.fixed_resistor_ohm * ratio / (1.0 - ratio)
    else:
        resistance = config.fixed_resistor_ohm * (1.0 - ratio) / ratio
    inv_t = (1.0 / config.t25_kelvin) + (math.log(resistance / config.ntc_r25_ohm) / config.beta_kelvin)
    temp_c = (1.0 / inv_t) - 273.15
    if not math.isfinite(temp_c) or not -40.0 <= temp_c <= 150.0:
        raise ValueError("Nhiệt độ NTC ngoài dải kiểm tra hợp lệ")
    return temp_c
