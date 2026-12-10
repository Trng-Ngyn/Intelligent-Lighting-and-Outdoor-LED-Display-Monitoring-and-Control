import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.ensemble._iforest import _average_path_length
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


class PreparedForest:
    """Reuse the fitted trees and their leaf depths for small serving batches."""

    def __init__(self, preprocessing, forest):
        self.preprocessing = preprocessing
        self.named_features = hasattr(preprocessing, "feature_names_in_")
        self.trees = tuple(
            (tree.tree_, node_depths + average_depths - 1.0)
            for tree, node_depths, average_depths in zip(
                forest.estimators_, forest._decision_path_lengths, forest._average_path_length_per_tree,
            )
        )
        self.normalizer = len(self.trees) * _average_path_length([forest.max_samples_])[0]
        self.offset = forest.offset_

    def decision_function(self, values):
        inputs = values if self.named_features else np.asarray(values)
        scaled = np.ascontiguousarray(self.preprocessing.transform(inputs), dtype=np.float32)
        depths = np.zeros(len(scaled), dtype=np.float64)
        for tree, leaf_depths in self.trees:
            depths += leaf_depths[tree.apply(scaled)]
        return -(2.0 ** (-depths / self.normalizer)) - self.offset


def prepare_forest(pipeline):
    if type(pipeline) is not Pipeline:
        return pipeline
    step_types = tuple(type(step) for _, step in pipeline.steps)
    if step_types != (SimpleImputer, StandardScaler, IsolationForest):
        return pipeline
    forest = pipeline.steps[-1][1]
    if not hasattr(forest, "estimators_"):
        return pipeline
    if (
        forest._max_features != forest.n_features_in_
        or forest.max_samples_ < 2
        or not hasattr(forest, "_decision_path_lengths")
        or not hasattr(forest, "_average_path_length_per_tree")
    ):
        return pipeline
    return PreparedForest(pipeline[:-1], forest)
