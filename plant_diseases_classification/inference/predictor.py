"""High-level predictor used by the CLI and the Redis worker."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any, Dict, Optional

from omegaconf import DictConfig
from PIL import Image

from plant_diseases_classification.data.labels import ClassSpace, load_class_space
from plant_diseases_classification.inference.onnx_backend import OnnxBackend
from plant_diseases_classification.inference.postprocessing import (
    build_prediction,
    joint_probabilities,
)
from plant_diseases_classification.inference.preprocessing import compute_warnings, prepare_batch
from plant_diseases_classification.inference.triton_backend import TritonBackend
from plant_diseases_classification.inference.types import Prediction
from plant_diseases_classification.training.metadata import read_metadata

LOGGER = logging.getLogger(__name__)


class Predictor:
    """Combine a backend, class space and thresholds into predictions."""

    def __init__(
        self,
        *,
        backend: Any,
        backend_name: str,
        class_space: ClassSpace,
        inference_cfg: DictConfig,
        data_cfg: DictConfig,
        model_name: str,
        model_version: str,
    ) -> None:
        self.backend = backend
        self.backend_name = backend_name
        self.class_space = class_space
        self.inference_cfg = inference_cfg
        self.data_cfg = data_cfg
        self.model_name = model_name
        self.model_version = model_version
        self.default_top_k = int(inference_cfg.top_k)
        self.thresholds = inference_cfg.thresholds
        self.warn_cfg = inference_cfg.warnings

    @property
    def info(self) -> Dict[str, Any]:
        """Model metadata and thresholds exposed to the backend API."""
        return {
            "name": self.model_name,
            "version": self.model_version,
            "backend": self.backend_name,
            "num_classes": self.class_space.num_conditions,
            "num_crops": self.class_space.num_crops,
            "classes_version": self.class_space.version,
            "thresholds": {
                "ok": float(self.thresholds.ok),
                "uncertain": float(self.thresholds.uncertain),
            },
        }

    def predict(self, image: Image.Image, top_k: Optional[int] = None) -> Prediction:
        """Preprocess a PIL image, run the backend and build a prediction."""
        if not isinstance(image, Image.Image):
            raise TypeError("predict expects a PIL.Image.Image")
        started = time.perf_counter()
        try:
            rgb = image if image.mode == "RGB" else image.convert("RGB")
            warnings = compute_warnings(rgb, self.warn_cfg)
            batch = prepare_batch(
                rgb,
                image_size=int(self.data_cfg.image_size),
                mean=self.data_cfg.mean,
                std=self.data_cfg.std,
            )
            crop_logits, condition_logits = self.backend.infer(batch)
            probabilities = joint_probabilities(
                crop_logits,
                condition_logits,
                self.class_space,
                temperature_crop=float(self.inference_cfg.temperature_crop),
                temperature_condition=float(self.inference_cfg.temperature_cond),
            )
            inference_ms = int((time.perf_counter() - started) * 1000)
            return build_prediction(
                probabilities,
                self.class_space,
                warnings=warnings,
                inference_ms=inference_ms,
                model_name=self.model_name,
                model_version=self.model_version,
                top_k=self.default_top_k if top_k is None else int(top_k),
                thresholds=self.thresholds,
            )
        except Exception as exc:
            if exc.__class__.__name__ == "ModelError":
                raise
            raise RuntimeError(f"prediction failed: {exc}") from exc

    def close(self) -> None:
        close = getattr(self.backend, "close", None)
        if callable(close):
            close()


def _resolve_classes_file(data_cfg: DictConfig) -> Path:
    path = Path(str(data_cfg.classes_file))
    if path.is_file():
        return path
    raise FileNotFoundError(
        f"classes file not found: {path}. Run `pdc prepare-data` or `dvc pull`."
    )


def load_predictor(cfg: DictConfig, backend: Optional[str] = None) -> Predictor:
    """Create a Predictor for the configured ``triton`` or ``onnx`` backend."""
    inference_cfg = cfg.inference
    backend_name = str(backend or inference_cfg.backend).lower()
    class_space = load_class_space(_resolve_classes_file(cfg.data))
    metadata = read_metadata(Path(cfg.paths.metadata_file))
    model_name = str(metadata.get("name", inference_cfg.model_name))
    model_version = str(metadata.get("version", inference_cfg.model_version))

    if backend_name == "triton":
        triton_backend = TritonBackend(
            url=str(inference_cfg.triton_url),
            model_name=str(inference_cfg.model_name),
            model_version=str(inference_cfg.model_version),
            input_name=str(inference_cfg.input_name),
            crop_output=str(inference_cfg.crop_output_name),
            condition_output=str(inference_cfg.condition_output_name),
        )
    elif backend_name == "onnx":
        triton_backend = OnnxBackend(
            model_path=Path(str(inference_cfg.onnx_model)),
            input_name=str(inference_cfg.input_name),
            crop_output=str(inference_cfg.crop_output_name),
            condition_output=str(inference_cfg.condition_output_name),
            device=str(inference_cfg.get("device", "cpu")),
        )
    else:
        raise ValueError(f"Unsupported inference backend: {backend_name!r}")

    LOGGER.info(
        "loaded %s predictor: model=%s version=%s classes=%s",
        backend_name,
        model_name,
        model_version,
        class_space.num_conditions,
    )
    return Predictor(
        backend=triton_backend,
        backend_name=backend_name,
        class_space=class_space,
        inference_cfg=inference_cfg,
        data_cfg=cfg.data,
        model_name=model_name,
        model_version=model_version,
    )
