"""ONNX export with numerical validation against the PyTorch checkpoint."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Dict, Tuple

import numpy as np
import torch
from omegaconf import DictConfig

from plant_diseases_classification.data.labels import load_class_space
from plant_diseases_classification.models.resnet50_twohead import (
    ResNet50TwoHead,
    load_model_from_checkpoint,
)
from plant_diseases_classification.paths import ensure_directory
from plant_diseases_classification.training.metadata import (
    build_metadata,
    read_metadata,
    write_metadata,
)

LOGGER = logging.getLogger(__name__)


class _ExportWrapper(torch.nn.Module):
    """Expose only the two logits tensors expected by the ONNX graph."""

    def __init__(self, model: ResNet50TwoHead) -> None:
        super().__init__()
        self.model = model

    def forward(self, inputs: torch.Tensor) -> Tuple[torch.Tensor, torch.Tensor]:
        crop_logits, condition_logits, _ = self.model(inputs)
        return crop_logits, condition_logits


def _export_to_onnx(
    wrapper: _ExportWrapper,
    dummy_input: torch.Tensor,
    output_file: Path,
    cfg: DictConfig,
) -> None:
    """Write the wrapper to ONNX using names, opset and dynamic axes from config."""
    kwargs = {
        "input_names": [str(cfg.export.input_name)],
        "output_names": [
            str(cfg.export.crop_output_name),
            str(cfg.export.condition_output_name),
        ],
        "opset_version": int(cfg.export.opset),
        "do_constant_folding": True,
        "dynamic_axes": (
            {
                str(cfg.export.input_name): {0: "batch"},
                str(cfg.export.crop_output_name): {0: "batch"},
                str(cfg.export.condition_output_name): {0: "batch"},
            }
            if bool(cfg.export.dynamic_batch)
            else None
        ),
    }
    try:
        torch.onnx.export(wrapper, dummy_input, str(output_file), dynamo=False, **kwargs)
    except TypeError:
        torch.onnx.export(wrapper, dummy_input, str(output_file), **kwargs)


def _validate_onnx(
    onnx_file: Path,
    wrapper: _ExportWrapper,
    dummy_input: torch.Tensor,
    cfg: DictConfig,
) -> Dict[str, float]:
    """Run the ONNX file and assert its logits match PyTorch within tolerances."""
    import onnx
    import onnxruntime as ort

    onnx.checker.check_model(str(onnx_file))
    session = ort.InferenceSession(str(onnx_file), providers=["CPUExecutionProvider"])
    outputs = session.run(
        [str(cfg.export.crop_output_name), str(cfg.export.condition_output_name)],
        {str(cfg.export.input_name): dummy_input.numpy()},
    )
    with torch.inference_mode():
        reference = wrapper(dummy_input)
    crop_difference = float(np.max(np.abs(outputs[0] - reference[0].numpy())))
    condition_difference = float(np.max(np.abs(outputs[1] - reference[1].numpy())))
    np.testing.assert_allclose(
        outputs[0],
        reference[0].numpy(),
        atol=float(cfg.export.atol),
        rtol=float(cfg.export.rtol),
        err_msg="ONNX crop logits do not match PyTorch",
    )
    np.testing.assert_allclose(
        outputs[1],
        reference[1].numpy(),
        atol=float(cfg.export.atol),
        rtol=float(cfg.export.rtol),
        err_msg="ONNX condition logits do not match PyTorch",
    )
    return {
        "max_abs_diff_crop": crop_difference,
        "max_abs_diff_condition": condition_difference,
    }


def export_onnx(cfg: DictConfig) -> Path:
    """Export the checkpoint to ONNX, validate it and record it in metadata."""
    checkpoint = Path(str(cfg.checkpoint))
    if not checkpoint.is_file():
        raise FileNotFoundError(
            f"Checkpoint not found: {checkpoint}. Run `pdc train` first or pass checkpoint=..."
        )
    class_space = load_class_space(cfg.data.classes_file)
    model = load_model_from_checkpoint(
        checkpoint,
        num_crops=class_space.num_crops,
        num_conditions=class_space.num_conditions,
        image_size=int(cfg.model.image_size),
        dropout_crop=float(cfg.model.dropout_crop),
        dropout_condition=float(cfg.model.dropout_condition),
        gem_p=float(cfg.model.gem_p),
        prefer_ema=True,
        device="cpu",
    )
    wrapper = _ExportWrapper(model)
    wrapper.eval()
    image_size = int(cfg.data.image_size)
    dummy_input = torch.randn(1, 3, image_size, image_size, dtype=torch.float32)
    output_dir = ensure_directory(Path(cfg.paths.onnx_dir))
    output_file = output_dir / "model.onnx"
    _export_to_onnx(wrapper, dummy_input, output_file, cfg)
    differences = _validate_onnx(output_file, wrapper, dummy_input, cfg)
    LOGGER.info("ONNX model written to %s (%s)", output_file, differences)

    metadata_path = Path(cfg.paths.metadata_file)
    metadata = read_metadata(metadata_path) or build_metadata(
        cfg, class_space, checkpoint=str(checkpoint)
    )
    exports = dict(metadata.get("exports") or {})
    exports["onnx"] = {
        "path": str(output_file),
        "opset": int(cfg.export.opset),
        "dynamic_batch": bool(cfg.export.dynamic_batch),
        **differences,
    }
    metadata["exports"] = exports
    write_metadata(metadata, metadata_path)
    return output_file
