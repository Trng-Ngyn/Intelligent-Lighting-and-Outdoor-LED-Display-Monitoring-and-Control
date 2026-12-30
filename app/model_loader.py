import json
import math
import warnings
from dataclasses import dataclass
from pathlib import Path

import joblib
import numpy as np
import onnxruntime as ort
from sklearn.exceptions import InconsistentVersionWarning
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

MODEL_DIR = Path(__file__).resolve().parents[1] / "models"
FEATURES = (
    "ambient_temp_c",
    "driver_temp_c",
    "led_temp_c",
    "voltage_v",
    "current_a",
    "power_w",
    "lumen_pct",
    "display_sync_ok",
    "sync_error_count",
)
MODEL_STATUS = {
    "isolation_forest": "loaded",
    "preprocessor": "loaded",
    "autoencoder": "loaded",
    "threshold": "loaded",
}


@dataclass(frozen=True)
class ModelBundle:
    isolation_forest: Pipeline
    imputer: SimpleImputer
    scaler: StandardScaler
    autoencoder: ort.InferenceSession
    threshold: float

    @classmethod
    def load(cls, model_dir: Path = MODEL_DIR) -> "ModelBundle":
        with warnings.catch_warnings():
            warnings.simplefilter("error", InconsistentVersionWarning)
            forest = joblib.load(model_dir / "isolation_forest.joblib")
            preprocessor = joblib.load(model_dir / "autoencoder_preprocessing.joblib")
        forest_features = tuple(forest.feature_names_in_)
        if forest_features != FEATURES or tuple(preprocessor["features"]) != FEATURES:
            raise ValueError("Model artifacts must use the nine W3-ML features in training order")
        # Validate the training column names once so inference can pass NumPy batches.
        del forest.named_steps["imputer"].feature_names_in_

        threshold_data = json.loads(
            (model_dir / "autoencoder_threshold.json").read_text(encoding="utf-8")
        )
        threshold = float(threshold_data["autoencoder_threshold"])
        if not math.isfinite(threshold) or threshold <= 0:
            raise ValueError("autoencoder_threshold must be finite and positive")

        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        autoencoder = ort.InferenceSession(
            str(model_dir / "autoencoder.onnx"), options, providers=["CPUExecutionProvider"]
        )
        bundle = cls(
            forest, preprocessor["imputer"], preprocessor["scaler"], autoencoder, threshold
        )
        bundle.score(bundle.imputer.statistics_.reshape(1, -1))
        return bundle

    def score(self, features: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        with np.errstate(over="raise", invalid="raise"):
            forest_scores = -self.isolation_forest.decision_function(features)
            scaled = self.scaler.transform(self.imputer.transform(features))
            reconstructed, = self.autoencoder.run(
                ["reconstruction"], {"features": scaled.astype(np.float32)}
            )
            if reconstructed.shape != scaled.shape:
                raise RuntimeError("Autoencoder reconstruction shape differs from input")
            errors = np.mean(np.square(scaled - reconstructed), axis=1)
        if not np.isfinite(forest_scores).all() or not np.isfinite(errors).all():
            raise ValueError("Model scores must be finite")
        return forest_scores, errors
