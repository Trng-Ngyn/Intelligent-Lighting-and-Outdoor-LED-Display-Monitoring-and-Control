import math

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, FiniteFloat, model_validator


class SensorSample(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: str | None = Field(default=None, min_length=1)
    power_w: FiniteFloat = Field(ge=0, validation_alias=AliasChoices("power_w", "W"))
    voltage_v: FiniteFloat = Field(ge=0, validation_alias=AliasChoices("voltage_v", "V"))
    current_a: FiniteFloat = Field(ge=0, validation_alias=AliasChoices("current_a", "A"))
    driver_temp_c: FiniteFloat | None = Field(
        default=None, validation_alias=AliasChoices("driver_temp_c", "temp_c", "Temp")
    )
    led_temp_c: FiniteFloat | None = None
    ambient_temp_c: FiniteFloat | None = None
    lumen_pct: FiniteFloat | None = Field(default=None, ge=0)
    lux: FiniteFloat | None = Field(
        default=None, ge=0, validation_alias=AliasChoices("lux", "illuminance_lx", "Lux")
    )
    baseline_lux: FiniteFloat | None = Field(default=None, gt=0)
    current_baseline_a: FiniteFloat | None = Field(default=None, gt=0)
    power_baseline_w: FiniteFloat | None = Field(default=None, gt=0)
    display_sync_ok: bool | None = None
    sync_error_count: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_measurements(self) -> "SensorSample":
        if self.driver_temp_c is None and self.led_temp_c is None:
            raise ValueError("Provide Temp, driver_temp_c or led_temp_c")
        if self.lumen_pct is None and self.lux is None:
            raise ValueError("Provide Lux or lumen_pct")
        if self.lumen_pct is None and self.lux is not None and self.baseline_lux is not None:
            self.lumen_pct = (self.lux / self.baseline_lux) * 100
            if not math.isfinite(self.lumen_pct):
                raise ValueError("Lux / baseline_lux is outside the supported range")
        return self


class PredictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch: list[SensorSample] = Field(
        min_length=1, max_length=500,
        examples=[[{"device_id": "LED-001", "W": 48, "V": 220, "A": 0.42, "Temp": 85, "Lux": 950}]],
    )


class Prediction(BaseModel):
    device_id: str | None
    is_anomaly: bool
    fault_code: str | None = None
    fault_name: str
    anomaly_score: float
    reasons: list[str] = Field(default_factory=list)


class PredictResponse(BaseModel):
    success: bool
    total_samples: int
    results: list[Prediction]
    model_status: dict[str, str]
