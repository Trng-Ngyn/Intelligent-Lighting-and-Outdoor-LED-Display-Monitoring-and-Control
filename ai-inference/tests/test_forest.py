from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.impute import SimpleImputer
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from app.forest import PreparedForest, prepare_forest
from app.model_loader import MODEL_DIR
from app.predictor import FEATURES


def test_prepared_forest_matches_the_shipped_models_scores():
    pipeline = joblib.load(Path(MODEL_DIR) / "isolation_forest.joblib")
    prepared = prepare_forest(pipeline)
    assert isinstance(prepared, PreparedForest)

    csv = Path(MODEL_DIR).parents[1] / "docs/w6-ml/examples/at06_demo.csv"
    inputs = pd.read_csv(csv)[FEATURES].astype(float)
    for count in (1, 50, 500):
        selected = inputs.iloc[:count]
        np.testing.assert_array_equal(
            prepared.decision_function(selected),
            pipeline.decision_function(selected),
        )


def test_forest_with_subsampled_features_uses_the_original_pipeline():
    data = np.random.default_rng(23).normal(size=(40, 4))
    pipeline = make_pipeline(
        SimpleImputer(), StandardScaler(),
        IsolationForest(max_features=0.5, n_estimators=4, random_state=23),
    ).fit(data)
    assert prepare_forest(pipeline) is pipeline
