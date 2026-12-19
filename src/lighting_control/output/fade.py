"""Fade phần mềm không blocking cho PWM/0-10V; dùng monotonic timestamp."""
from __future__ import annotations
from dataclasses import dataclass
import math
from typing import Optional


@dataclass
class SoftwareFadeController:
    current_pct: float = 0.0
    start_pct: float = 0.0
    target_pct: float = 0.0
    start_seconds: float = 0.0
    duration_seconds: float = 4.0
    active: bool = False

    def start(self, target_pct: float, now_seconds: float, duration_seconds: float = 4.0) -> None:
        if not math.isfinite(target_pct) or not 0 <= target_pct <= 100:
            raise ValueError("target_pct phải thuộc [0,100]")
        if not math.isfinite(duration_seconds) or duration_seconds <= 0:
            raise ValueError("duration_seconds phải > 0")
        self.start_pct = self.current_pct
        self.target_pct = target_pct
        self.start_seconds = now_seconds
        self.duration_seconds = duration_seconds
        self.active = self.start_pct != self.target_pct
        if not self.active:
            self.current_pct = target_pct

    def tick(self, now_seconds: float) -> float:
        if not self.active:
            return self.current_pct
        elapsed = max(0.0, now_seconds - self.start_seconds)
        ratio = min(1.0, elapsed / self.duration_seconds)
        # Linear-in-time ramp; perceptual output curve belongs to selected driver/backend.
        self.current_pct = self.start_pct + (self.target_pct - self.start_pct) * ratio
        if ratio >= 1.0:
            self.current_pct = self.target_pct
            self.active = False
        return self.current_pct
