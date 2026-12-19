"""Chọn đúng một đường output và chỉ thực thi khi Safety Supervisor cho phép."""
from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from ..contracts import ErrorInfo, ModuleResult, ModuleStatus
from .backends import OutputBackend


class OutputMode(str, Enum):
    PWM_0_10V = "PWM_0_10V"
    DALI = "DALI"


@dataclass
class OutputResult:
    mode: str
    status: str
    requested_brightness_pct: float
    final_brightness_pct: float
    command_sent: bool
    physical_output_verified: bool = False
    backend_result: dict = field(default_factory=dict)
    error: Optional[str] = None

    def to_dict(self) -> dict:
        return {"mode": self.mode, "status": self.status,
                "requested_brightness_pct": self.requested_brightness_pct,
                "final_brightness_pct": self.final_brightness_pct,
                "command_sent": self.command_sent,
                "physical_output_verified": self.physical_output_verified,
                "backend_result": self.backend_result, "error": self.error}


class LightingOutputManager:
    def __init__(self, mode: OutputMode, *, pwm_backend: Optional[OutputBackend] = None,
                 dali_backend: Optional[OutputBackend] = None) -> None:
        self.mode = OutputMode(mode)
        self.backends = {OutputMode.PWM_0_10V: pwm_backend, OutputMode.DALI: dali_backend}
        if self.backends[self.mode] is None:
            raise ValueError(f"Backend {self.mode.value} chưa được cấu hình")
        self.last_commanded_pct = 0.0

    @property
    def active_backend(self) -> OutputBackend:
        backend = self.backends[self.mode]
        assert backend is not None
        return backend

    def apply_safety_decision(self, decision) -> OutputResult:
        """Nhận SafetyDecision; không nhận brightness thô từ MQTT để actuate."""
        requested = float(getattr(decision, "requested_brightness_pct", 0.0) or 0.0)
        final = float(getattr(decision, "final_brightness_pct", 0.0))
        authorized = bool(getattr(decision, "execution_authorized", False))
        action = getattr(decision, "action", "")
        if not authorized:
            return OutputResult(self.mode.value, "BLOCKED_BY_SAFETY", requested,
                                self.last_commanded_pct, False, error=f"SAFETY_NOT_AUTHORIZED:{action}")
        return self.apply_final_brightness(final, requested=requested)

    def apply_final_brightness(self, final_brightness_pct: float,
                               *, requested: Optional[float] = None) -> OutputResult:
        if not 0 <= final_brightness_pct <= 100:
            return OutputResult(self.mode.value, "REJECTED", requested or final_brightness_pct,
                                self.last_commanded_pct, False, error="BRIGHTNESS_OUT_OF_RANGE")
        try:
            result = self.active_backend.set_brightness(final_brightness_pct)
        except Exception as exc:
            return OutputResult(self.mode.value, "FAILED", requested if requested is not None else final_brightness_pct,
                                self.last_commanded_pct, False, error=str(exc))
        self.last_commanded_pct = final_brightness_pct
        return OutputResult(self.mode.value, "SENT_UNVERIFIED",
                            requested if requested is not None else final_brightness_pct,
                            final_brightness_pct, True, False, result)

    def emergency_off(self) -> OutputResult:
        try:
            result = self.active_backend.emergency_off()
        except Exception as exc:
            return OutputResult(self.mode.value, "FAILED", self.last_commanded_pct,
                                0.0, False, error=str(exc))
        self.last_commanded_pct = 0.0
        return OutputResult(self.mode.value, "OFF_COMMAND_SENT_UNVERIFIED",
                            0.0, 0.0, True, False, result)
