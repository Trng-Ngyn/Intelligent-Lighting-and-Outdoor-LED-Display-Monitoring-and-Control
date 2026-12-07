from typing import Literal, Optional, List
from pydantic import BaseModel, ConfigDict, Field, model_validator


class SensorSample(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False, extra="forbid")

    device_id: str = Field(..., min_length=1)

    ambient_temp_c: float
    driver_temp_c: float
    led_temp_c: float
    voltage_v: float
    current_a: float
    power_w: float
    lumen_pct: float
    display_sync_ok: bool
    sync_error_count: int = Field(..., ge=0)

    # Optional W3-ML reference values. They are used for F02 rule checks
    # and are deliberately excluded from the nine model input features.
    current_baseline_a: Optional[float] = Field(default=None, gt=0)
    power_baseline_w: Optional[float] = Field(default=None, gt=0)


class StagingSample(BaseModel):
    """AT 06 observation enriched from signed telemetry and command history."""

    model_config = ConfigDict(allow_inf_nan=False, extra="forbid")

    taxonomy: Literal["at06-v1"]
    device_id: str = Field(min_length=1, max_length=64)
    voltage_v: float | None = Field(default=None, ge=0, le=1000)
    current_a: float | None = Field(default=None, ge=0, le=10000)
    relay_on: bool | None = None
    requested_brightness_pct: float | None = Field(default=None, ge=0, le=100)
    dimming_stuck: bool = False
    operating_temperature_c: float | None = Field(default=None, ge=-80, le=250)
    overheat_seconds: float = Field(default=0, ge=0)
    telemetry_silence_seconds: float = Field(default=0, ge=0)
    model_features: SensorSample | None = None

    @model_validator(mode="after")
    def matching_device(self):
        if self.model_features is not None and self.model_features.device_id != self.device_id:
            raise ValueError("model_features.device_id must match device_id")
        return self


class PredictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch: List[SensorSample | StagingSample] = Field(..., min_length=1, max_length=500)


class Prediction(BaseModel):
    device_id: str
    taxonomy: Literal["w3-ml-v1", "at06-v1"] = "w3-ml-v1"
    model_features_used: bool = True
    model_anomaly: bool = False
    is_anomaly: bool
    fault_code: Optional[str] = None
    fault_name: str
    anomaly_score: Optional[float] = None
    reasons: List[str] = Field(default_factory=list)


class PredictResponse(BaseModel):
    success: bool
    total_samples: int
    results: List[Prediction]
    model_status: dict
