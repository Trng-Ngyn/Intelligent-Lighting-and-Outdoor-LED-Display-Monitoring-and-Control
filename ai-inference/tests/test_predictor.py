import numpy as np

from app.predictor import predict_batch
from app.schemas import SensorSample


class PassThrough:
    def transform(self, values):
        if hasattr(values, "to_numpy"):
            return values.to_numpy(dtype=float)
        return np.asarray(values, dtype=float)


class NormalForest:
    def predict(self, values):
        return np.ones(len(values), dtype=int)

    def decision_function(self, values):
        return np.ones(len(values), dtype=float)


class IdentityAutoencoder:
    def predict(self, values, verbose=0):
        return np.asarray(values)


class Models:
    preprocessor = {
        "features": [
            "ambient_temp_c", "driver_temp_c", "led_temp_c",
            "voltage_v", "current_a", "power_w", "lumen_pct",
            "display_sync_ok", "sync_error_count",
        ],
        "imputer": PassThrough(),
        "scaler": PassThrough(),
    }
    isolation_forest = NormalForest()
    autoencoder = IdentityAutoencoder()
    threshold = 0.01


def test_predict_batch_preserves_device_and_f02_baseline_rule():
    item = SensorSample(
        device_id="led-001", ambient_temp_c=30, driver_temp_c=50,
        led_temp_c=55, voltage_v=220, current_a=0.45, power_w=45,
        lumen_pct=95, display_sync_ok=True, sync_error_count=0,
        current_baseline_a=0.30,
    )
    result = predict_batch([item], Models())[0]
    assert result["device_id"] == "led-001"
    assert result["fault_code"] == "F02"
    assert result["is_anomaly"] is True


class CallableAutoencoder:
    def __init__(self):
        self.called_with_training_false = False

    def __call__(self, values, training=False):
        self.called_with_training_false = (training is False)
        return np.asarray(values)


class OptimizedModels(Models):
    autoencoder = CallableAutoencoder()


def test_predict_batch_uses_direct_autoencoder_call_for_in_memory_batch():
    models = OptimizedModels()
    item = SensorSample(
        device_id="led-direct", ambient_temp_c=30, driver_temp_c=50,
        led_temp_c=55, voltage_v=220, current_a=0.20, power_w=40,
        lumen_pct=95, display_sync_ok=True, sync_error_count=0,
    )
    result = predict_batch([item], models)[0]
    assert result["is_anomaly"] is False
    assert models.autoencoder.called_with_training_false is True


def test_predict_batch_uses_single_isolation_forest_decision_pass():
    class DecisionOnlyForest:
        def __init__(self):
            self.decision_calls = 0

        def predict(self, values):
            raise AssertionError("predict() would trigger a duplicate tree pass")

        def decision_function(self, values):
            self.decision_calls += 1
            return np.ones(len(values), dtype=float)

    class DecisionOnlyModels(Models):
        isolation_forest = DecisionOnlyForest()

    models = DecisionOnlyModels()
    item = SensorSample(
        device_id="led-single-pass", ambient_temp_c=30, driver_temp_c=50,
        led_temp_c=55, voltage_v=220, current_a=0.20, power_w=40,
        lumen_pct=95, display_sync_ok=True, sync_error_count=0,
    )
    predict_batch([item], models)
    assert models.isolation_forest.decision_calls == 1
