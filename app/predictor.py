import numpy as np

from .classifier import classify
from .model_loader import FEATURES, ModelBundle
from .schemas import Prediction, SensorSample


def predict_batch(samples: list[SensorSample], models: ModelBundle) -> list[Prediction]:
    features = np.array(
        [[getattr(sample, feature) for feature in FEATURES] for sample in samples], dtype=np.float64
    )
    forest_scores, errors = models.score(features)

    results = []
    for sample, forest_score, error in zip(
        samples, forest_scores.tolist(), errors.tolist(), strict=True
    ):
        code, name, reasons = classify(sample)
        if forest_score > 0:
            reasons.append("Isolation Forest phat hien bat thuong")
        if error > models.threshold:
            reasons.append(f"Autoencoder reconstruction error {error:.6f} > {models.threshold:.6f}")
        if not code and reasons:
            code, name = "ANOMALY", "Bat thuong chua phan loai"

        results.append(Prediction(
            device_id=sample.device_id,
            is_anomaly=code is not None,
            fault_code=code,
            fault_name=name,
            anomaly_score=error,
            reasons=reasons,
        ))
    return results
