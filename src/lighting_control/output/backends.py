"""Backend điều khiển; simulator không giả mạo trạng thái đo được của đèn thật."""
from __future__ import annotations
from dataclasses import dataclass
from typing import Protocol

from .arc_power_mapper import DaliDeviceRange, DaliLogarithmicArcPowerMapper
from .pwm_mapper import Pwm010VMapper


class OutputBackend(Protocol):
    name: str
    def set_brightness(self, brightness_pct: float) -> dict: ...
    def emergency_off(self) -> dict: ...


@dataclass
class SimulatedPwmOutput:
    mapper: Pwm010VMapper
    name: str = "PWM_0_10V_SIMULATOR"
    last_brightness_pct: float = 0.0
    last_duty: int = 0

    def set_brightness(self, brightness_pct: float) -> dict:
        duty = self.mapper.to_duty(brightness_pct)
        self.last_brightness_pct = brightness_pct
        self.last_duty = duty
        return {"backend": self.name, "command_sent": True, "brightness_pct": brightness_pct,
                "pwm_duty": duty, "pwm_max": self.mapper.max_duty,
                "expected_analog_voltage_v": self.mapper.expected_analog_voltage(brightness_pct),
                "physical_output_verified": False}

    def emergency_off(self) -> dict:
        return self.set_brightness(0.0)


class SimulatedDaliBus:
    def __init__(self) -> None:
        self.frames: list[tuple[str, int, int]] = []
        self.available = True

    def send_arc_power(self, address: str, arc_power: int) -> bool:
        if not self.available:
            return False
        self.frames.append((address, arc_power, 0xFFFF))
        return True

    def set_fade_time(self, address: str, setting: int) -> bool:
        if not self.available:
            return False
        self.frames.append((address, -setting, 0xFFFF))
        return True


@dataclass
class DaliOutputBackend:
    bus: SimulatedDaliBus
    mapper: DaliLogarithmicArcPowerMapper
    address: str = "BROADCAST"
    device_range: DaliDeviceRange = DaliDeviceRange()
    name: str = "DALI_SIMULATOR"

    def set_brightness(self, brightness_pct: float) -> dict:
        arc = self.mapper.map_percent(brightness_pct, self.device_range)
        if not self.bus.send_arc_power(self.address, arc):
            raise RuntimeError("DALI_BUS_SEND_FAILED")
        return {"backend": self.name, "command_sent": True, "brightness_pct": brightness_pct,
                "arc_power_level": arc, "physical_output_verified": False}

    def emergency_off(self) -> dict:
        return self.set_brightness(0.0)

