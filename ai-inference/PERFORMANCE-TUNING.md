# W6 inference performance

For the bundled Isolation Forest, startup prepares each tree's leaf-depth table from the fitted pipeline. Each prediction batch uses scikit-learn's tree traversal and the fitted normalizer and offset to compute the decision scores. Other pipeline layouts and forests with subsampled features use their original `decision_function`.

The Autoencoder uses a TensorFlow graph with a variable batch dimension and `training=False`. Startup runs one synthetic batch through the application in-process. The startup call warms request validation, the inference worker pool and response serialization before the listener becomes ready. Thread settings are explicit in the inference image.

The W6 demo opens a reusable HTTP connection, checks `/health` and records the duration of that request. It counts every batch-50 POST starting with the first prediction. HTTP time is the basis for the latency gate. The report also records API and inference durations from the `Server-Timing` header to help investigate slow requests. Partial batches contribute to accuracy.

The `at06-v1` contract separates the general model signal from the four named project faults. W3 keeps its original simulated labels. Benchmarks record the taxonomy, dataset fingerprint and how many samples used the actual models.

[Run the evaluator](../W6-HUONG-DAN.md) · [Validation status](../reports/w6_validation_status.md)
