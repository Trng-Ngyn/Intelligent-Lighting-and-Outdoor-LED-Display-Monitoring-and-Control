"""Convert the W3-ML Keras Dense weights to PyTorch and export CPU inference to ONNX."""

import io
import json
from pathlib import Path
from zipfile import ZipFile

import h5py
import numpy as np
import onnx
import onnxruntime as ort
import torch
from torch import nn

MODEL_DIR = Path(__file__).resolve().parents[1] / "models"
WIDTHS = (9, 16, 6, 16, 9)


@torch.inference_mode()
def export_autoencoder(source: Path, target: Path) -> float:
    model_layers = []
    matrices = []
    with ZipFile(source) as archive:
        config = json.loads(archive.read("config.json"))["config"]["layers"]
        if [layer["class_name"] for layer in config] != ["InputLayer"] + ["Dense"] * 4:
            raise ValueError("Expected the W3-ML sequential Autoencoder with four Dense layers")

        with h5py.File(io.BytesIO(archive.read("model.weights.h5"))) as weights:
            for index, layer in enumerate(config[1:]):
                settings = layer["config"]
                in_features, out_features = WIDTHS[index:index + 2]
                activation = "relu" if index < 3 else "linear"
                if settings["units"] != out_features or settings["activation"] != activation:
                    raise ValueError(f"Unexpected Dense architecture at layer {index + 1}")

                variables = weights[f"layers/{settings['name']}/vars"]
                kernel = variables["0"][:]
                bias = variables["1"][:]
                linear = nn.Linear(in_features, out_features)
                linear.weight.copy_(torch.from_numpy(kernel.T))
                linear.bias.copy_(torch.from_numpy(bias))
                model_layers.append(linear)
                if activation == "relu":
                    model_layers.append(nn.ReLU())
                matrices.append((kernel, bias))

    model = nn.Sequential(*model_layers).eval()
    features = np.random.default_rng(20261114).standard_normal((50, WIDTHS[0]), dtype=np.float32)
    expected = features
    for index, (kernel, bias) in enumerate(matrices):
        expected = expected @ kernel + bias
        if index < len(matrices) - 1:
            expected = np.maximum(expected, 0)

    torch_input = torch.from_numpy(features)
    torch.onnx.export(
        model,
        torch_input,
        str(target),
        input_names=["features"],
        output_names=["reconstruction"],
        dynamic_axes={"features": {0: "batch"}, "reconstruction": {0: "batch"}},
        opset_version=17,
        dynamo=False,
    )
    onnx.checker.check_model(target)
    session = ort.InferenceSession(str(target), providers=["CPUExecutionProvider"])
    actual, = session.run(["reconstruction"], {"features": features})
    np.testing.assert_allclose(model(torch_input).numpy(), expected, atol=1e-6, rtol=1e-5)
    np.testing.assert_allclose(actual, expected, atol=1e-6, rtol=1e-5)
    return float(np.max(np.abs(actual - expected)))


if __name__ == "__main__":
    difference = export_autoencoder(MODEL_DIR / "autoencoder.keras", MODEL_DIR / "autoencoder.onnx")
    print(f"Exported models/autoencoder.onnx. Max reconstruction difference: {difference:.2g}")
