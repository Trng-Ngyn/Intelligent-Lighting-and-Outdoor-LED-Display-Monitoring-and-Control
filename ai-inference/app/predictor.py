
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer

from .classifier import classify, classify_staging
from .schemas import SensorSample


FEATURES = [
    "ambient_temp_c",
    "driver_temp_c",
    "led_temp_c",
    "voltage_v",
    "current_a",
    "power_w",
    "lumen_pct",
    "display_sync_ok",
    "sync_error_count",
]


def model_scores(samples, models):
    # Chuyển dữ liệu cảm biến thành DataFrame 9 đặc trưng
    rows = [
        [
            s.ambient_temp_c,
            s.driver_temp_c,
            s.led_temp_c,
            s.voltage_v,
            s.current_a,
            s.power_w,
            s.lumen_pct,
            int(s.display_sync_ok),
            s.sync_error_count,
        ]
        for s in samples
    ]

    X = pd.DataFrame(rows, columns=FEATURES, dtype=float)
    numeric_values = X.to_numpy()

    if not np.isfinite(numeric_values).all():
        raise ValueError("Du lieu cam bien phai la so huu han")

    # Kiểm tra cấu trúc mô hình
    if models.preprocessor is None:
        raise RuntimeError("Khong tai duoc bo tien xu ly W3-ML")

    prep = models.preprocessor

    if prep.get("features") != FEATURES:
        raise ValueError("Danh sach 9 features khong khop W3-ML")

    # Tiền xử lý giống W3-ML
    imputer = prep["imputer"]
    imputer_input = X
    if type(imputer) is SimpleImputer and not hasattr(imputer, "feature_names_in_"):
        imputer_input = numeric_values
    X_imputed = imputer.transform(imputer_input)
    X_scaled = prep["scaler"].transform(X_imputed)

    # Isolation Forest
    if_flags = [False] * len(samples)
    if_scores = [None] * len(samples)

    if models.isolation_forest is not None:
        raw_scores = np.asarray(
            models.isolation_forest.decision_function(X), dtype=float
        )
        if_flags = (raw_scores < 0.0).tolist()
        if_scores = [float(-v) for v in raw_scores]

    # Autoencoder
    ae_flags = [False] * len(samples)
    ae_errors = [None] * len(samples)

    if (
        models.autoencoder is not None
        and models.threshold is not None
    ):
        if callable(models.autoencoder):
            reconstructed = models.autoencoder(X_scaled, training=False)
            if hasattr(reconstructed, 'numpy'):
                reconstructed = reconstructed.numpy()
            else:
                reconstructed = np.asarray(reconstructed)
        else:
            reconstructed = models.autoencoder.predict(
                X_scaled, verbose=0
            )

        errors = np.mean(
            np.square(X_scaled - reconstructed),
            axis=1
        )

        ae_errors = [float(v) for v in errors]
        ae_flags = (errors > models.threshold).tolist()

    return list(zip(if_flags, if_scores, ae_flags, ae_errors))


def predict_batch(samples, models):
    """Predict on legacy W3 samples using a single pass through both models."""
    results = []
    for sample, scores in zip(samples, model_scores(samples, models)):
        results.append(format_prediction(sample, scores, models.threshold))
    return results


def predict_request(samples, models):
    feature_rows = []
    feature_indices = []
    for index, sample in enumerate(samples):
        features = sample if isinstance(sample, SensorSample) else sample.model_features
        if features is not None:
            feature_indices.append(index)
            feature_rows.append(features)
    scores = dict(zip(feature_indices, model_scores(feature_rows, models))) if feature_rows else {}
    return [format_prediction(sample, scores.get(index), models.threshold)
            for index, sample in enumerate(samples)]


def format_prediction(sample, scores, threshold):
    is_legacy = isinstance(sample, SensorSample)
    code, name, reasons = classify(sample) if is_legacy else classify_staging(sample)
    if_flag, if_score, ae_flag, ae_error = scores or (False, None, False, None)
    model_anomaly = if_flag or ae_flag
    is_anomaly = bool(code) or (is_legacy and model_anomaly)

    if code and is_legacy:
        reasons.append("Phat hien loi theo quy tac F01-F04")
    if if_flag:
        reasons.append("Isolation Forest phat hien bat thuong")
    if ae_flag:
        reasons.append(f"Autoencoder reconstruction error {ae_error:.6f} vuot threshold {threshold:.6f}")
    if not code and is_anomaly:
        code = "ANOMALY"
        name = "Bat thuong chua phan loai"

    return {
        "device_id": sample.device_id,
        "taxonomy": "w3-ml-v1" if is_legacy else sample.taxonomy,
        "model_features_used": scores is not None,
        "model_anomaly": model_anomaly,
        "is_anomaly": is_anomaly,
        "fault_code": code,
        "fault_name": name,
        "anomaly_score": ae_error if ae_error is not None else if_score,
        "reasons": reasons,
    }
