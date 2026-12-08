"""ONNX Runtime backend used by the CLI and tests."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Tuple

import numpy as np

from plant_diseases_classification.inference.types import ModelError

LOGGER = logging.getLogger(__name__)


class OnnxBackend:
    """ONNX Runtime session exposing the two-head inference interface."""

    def __init__(
        self,
        *,
        model_path: Path,
        input_name: str,
        crop_output: str,
        condition_output: str,
        device: str = "cpu",
    ) -> None:
        try:
            import onnxruntime as ort
        except ImportError as exc:
            raise ModelError("onnxruntime is required for the ONNX backend") from exc
        path = Path(model_path)
        if not path.is_file():
            raise ModelError(f"ONNX model not found: {path}. Run `pdc export-onnx` first.")
        available = ort.get_available_providers()
        providers = ["CPUExecutionProvider"]
        if str(device).lower() == "cuda" and "CUDAExecutionProvider" in available:
            providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
        self.session = ort.InferenceSession(str(path), providers=providers)
        self.input_name = str(input_name)
        self.crop_output = str(crop_output)
        self.condition_output = str(condition_output)
        session_inputs = [item.name for item in self.session.get_inputs()]
        session_outputs = [item.name for item in self.session.get_outputs()]
        if self.input_name not in session_inputs:
            self.input_name = session_inputs[0]
        if self.crop_output not in session_outputs or self.condition_output not in session_outputs:
            raise ModelError(
                f"ONNX outputs {session_outputs} do not contain "
                f"{self.crop_output!r} and {self.condition_output!r}"
            )
        LOGGER.info("ONNX runtime providers: %s", self.session.get_providers())

    def infer(self, batch: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """Run one batch and return crop/condition logits for its first row."""
        try:
            outputs = self.session.run(
                [self.crop_output, self.condition_output],
                {self.input_name: np.ascontiguousarray(batch, dtype=np.float32)},
            )
        except Exception as exc:
            raise ModelError(f"ONNX inference failed: {exc}") from exc
        crop_logits = np.asarray(outputs[0], dtype=np.float32)
        condition_logits = np.asarray(outputs[1], dtype=np.float32)
        return crop_logits[0], condition_logits[0]

    def close(self) -> None:
        return None
