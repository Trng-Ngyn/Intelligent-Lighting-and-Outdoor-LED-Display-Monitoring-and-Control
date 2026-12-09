# Technical architecture · W6 anomaly inference

See the [W6 integration and fault contract](docs/w6-ml/README.md) and the [deployment guide](W6-HUONG-DAN.md).

The adapter consumes authenticated MQTT telemetry and receives AT 06 predictions over the internal Compose data network. Command context comes from a restricted database view. Signed alerts go through the Staging dispatcher to PostgreSQL, a tenant/site-scoped HTTP API, and the Web Alarms page. The inference service loads the W5 models and accepts complete producer-supplied feature vectors for generic scoring. The AT 06 response reports the project fault code and the model signal in distinct fields.
