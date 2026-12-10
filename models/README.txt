W5-ML runtime model artifacts

Isolation Forest and Autoencoder preprocessing are the original W3-ML artifacts.
Both Scikit-Learn artifacts were serialized with Scikit-Learn 1.9.1.
autoencoder.keras contains the original trained checkpoint. The PyTorch exporter
in tools/export_w5_autoencoder.py converts the four Dense layers to autoencoder.onnx.
The reconstruction threshold remains 0.021781871676763383.
