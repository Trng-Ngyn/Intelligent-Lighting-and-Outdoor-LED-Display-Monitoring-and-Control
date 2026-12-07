from datetime import datetime, timedelta, timezone

from app.classifier import classify_staging
from app.predictor import format_prediction
from app.schemas import StagingSample
from scripts.telemetry_history import DeviceHistory


def observation(**values):
    return StagingSample(taxonomy="at06-v1", device_id="light-1", **values)


def metric(value, unit, quality="measured"):
    return {"value": value, "unit": unit, "quality": quality}


def test_power_loss_requires_relay_and_positive_command():
    assert classify_staging(observation(voltage_v=0, relay_on=True))[0] is None
    assert classify_staging(observation(voltage_v=0, relay_on=False, requested_brightness_pct=50))[0] is None
    assert classify_staging(observation(voltage_v=0, relay_on=True, requested_brightness_pct=50))[0] == "F01"


def test_stuck_brightness_requires_actual_ack_and_unchanged_readback():
    device = DeviceHistory()
    start = datetime.now(timezone.utc)
    command = {"state": "executed", "command_id": "command-1", "brightness": 75,
               "ack_at": start, "expires_at": start + timedelta(seconds=60)}

    def read_at(seconds, brightness, context):
        now = start + timedelta(seconds=seconds)
        values = device.observe(timestamp=now, metrics={"dimming_pct": metric(brightness, "%")},
                                kind="light", heartbeat_s=5, command=context)
        return classify_staging(observation(**values))[0]

    assert read_at(1, 20, dict(command, state="sent")) is None
    assert read_at(2, 20, command) is None
    assert read_at(7, 20, command) == "F02"
    assert read_at(12, 40, command) is None
    assert read_at(17, 75, command) is None
    assert read_at(22, 20, dict(command, state="verified")) is None


def test_overheat_is_continuous_and_requires_measured_temperature():
    device = DeviceHistory()
    start = datetime.now(timezone.utc)

    def read_at(seconds, temp=82, quality="measured"):
        now = start + timedelta(seconds=seconds)
        values = device.observe(timestamp=now, metrics={"temperature_c": metric(temp, "°C", quality)},
                                kind="light", heartbeat_s=5, command=None)
        return classify_staging(observation(**values))[0]

    for elapsed in range(0, 301, 5):
        assert read_at(elapsed) is None
    assert read_at(305) == "F03"
    assert read_at(310, quality="invalid") is None
    assert read_at(315) is None
    assert read_at(400) is None


def test_loss_threshold_and_reconnect_baseline():
    device = DeviceHistory()
    assert device.silence(300, 0) == 0
    device.last_contact = 100
    assert classify_staging(observation(telemetry_silence_seconds=device.silence(280, 0)))[0] is None
    assert classify_staging(observation(telemetry_silence_seconds=device.silence(281, 0)))[0] == "F04"
    assert device.silence(281, 260) == 21



def test_model_signal_is_visible_without_promoting_it_to_an_at06_code():
    result = format_prediction(observation(), (True, 0.1, True, 0.2), 0.01)
    assert result["model_features_used"] is True
    assert result["model_anomaly"] is True
    assert result["is_anomaly"] is False
    assert result["fault_code"] is None
