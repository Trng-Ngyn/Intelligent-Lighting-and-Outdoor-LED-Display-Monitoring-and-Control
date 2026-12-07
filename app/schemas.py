from typing import Optional, List
from pydantic import BaseModel, ConfigDict, Field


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


class PredictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch: List[SensorSample] = Field(..., min_length=1, max_length=500)


class Prediction(BaseModel):
    device_id: str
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
