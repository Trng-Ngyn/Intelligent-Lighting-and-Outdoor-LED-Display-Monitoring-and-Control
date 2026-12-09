from app.classifier import classify
from app.schemas import SensorSample


def sample(**overrides):
    values = {
        "device_id": "test-led",
        "ambient_temp_c": 30.0,
        "driver_temp_c": 50.0,
        "led_temp_c": 55.0,
        "voltage_v": 220.0,
        "current_a": 0.20,
        "power_w": 40.0,
        "lumen_pct": 95.0,
        "display_sync_ok": True,
        "sync_error_count": 0,
    }
    values.update(overrides)
    return SensorSample(**values)


def test_f01_overheat():
    assert classify(sample(led_temp_c=80.1))[0] == "F01"


def test_f02_current_surge_uses_baseline_not_absolute_current():
    # 0.44 A is not a fault by itself; it is a fault only relative to 0.30 A.
    normal, _, _ = classify(sample(current_a=0.44))
    fault, _, _ = classify(sample(current_a=0.44, current_baseline_a=0.30))
    assert normal is None
    assert fault == "F02"


def test_f02_power_drift_uses_baseline():
    fault, _, _ = classify(sample(power_w=50.0, power_baseline_w=40.0))
    assert fault == "F02"


def test_f03_lumen_degradation():
    assert classify(sample(lumen_pct=79.9))[0] == "F03"


def test_f04_sync_dropout():
    assert classify(sample(display_sync_ok=False))[0] == "F04"


def test_priority_matches_w3_taxonomy():
    # W3 primary fault_code priority: F01, then F02, then F03, then F04.
    result = classify(sample(
        led_temp_c=81, current_a=0.5, current_baseline_a=0.3,
        lumen_pct=50, display_sync_ok=False,
    ))
    assert result[0] == "F01"


def test_missing_f02_baseline_does_not_guess_absolute_threshold():
    assert classify(sample(current_a=0.70))[0] is None
