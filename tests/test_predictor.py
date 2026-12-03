"""Predictor orchestration with a synthetic inference backend."""

from __future__ import annotations

import numpy as np
import pytest
from omegaconf import OmegaConf
from PIL import Image

from plant_diseases_classification.data.labels import ClassSpace
from plant_diseases_classification.inference.predictor import Predictor


def make_space() -> ClassSpace:
    return ClassSpace(
        version="test",
        crops=[
            {"id": "apple", "name_en": "Apple", "name_ru": "Apple"},
            {"id": "tomato", "name_en": "Tomato", "name_ru": "Tomato"},
        ],
        conditions=[
            {
                "label": "apple___healthy",
                "crop_id": "apple",
                "condition_id": "healthy",
                "is_healthy": True,
                "name_en": "Healthy",
                "name_ru": "Healthy",
            },
            {
                "label": "apple___scab",
                "crop_id": "apple",
                "condition_id": "scab",
                "is_healthy": False,
                "name_en": "Scab",
                "name_ru": "Scab",
            },
            {
                "label": "tomato___late_blight",
                "crop_id": "tomato",
                "condition_id": "late_blight",
                "is_healthy": False,
                "name_en": "Late blight",
                "name_ru": "Late blight",
            },
        ],
    )


class FakeBackend:
    def __init__(self, crop_logits: np.ndarray, condition_logits: np.ndarray):
        self.crop_logits = crop_logits
        self.condition_logits = condition_logits
        self.calls = 0

    def infer(self, batch: np.ndarray):
        self.calls += 1
        assert batch.shape == (1, 3, 256, 256)
        return self.crop_logits, self.condition_logits


def make_predictor(backend: FakeBackend, *, ok: float = 0.5) -> Predictor:
    return Predictor(
        backend=backend,
        backend_name="fake",
        class_space=make_space(),
        inference_cfg=OmegaConf.create(
            {
                "top_k": 3,
                "temperature_crop": 1.0,
                "temperature_cond": 1.0,
                "thresholds": {"ok": ok, "uncertain": ok},
                "warnings": {
                    "low_resolution_min_side": 384,
                    "blurry_laplacian_var": 1.0,
                    "too_dark_mean_brightness": 1.0,
                },
            }
        ),
        data_cfg=OmegaConf.create(
            {
                "image_size": 256,
                "mean": [0.485, 0.456, 0.406],
                "std": [0.229, 0.224, 0.225],
            }
        ),
        model_name="synthetic",
        model_version="1",
    )


def test_predictor_composes_heads_and_warnings() -> None:
    backend = FakeBackend(
        crop_logits=np.array([0.0, 5.0]),
        condition_logits=np.array([0.0, 0.0, 5.0]),
    )
    prediction = make_predictor(backend).predict(Image.new("RGB", (64, 64)))
    assert backend.calls == 1
    assert prediction.label == "tomato___late_blight"
    assert prediction.crop_id == "tomato"
    assert prediction.model_name == "synthetic"
    assert "low_resolution" in prediction.warnings
    assert prediction.inference_ms >= 0


def test_predictor_returns_unsupported_for_a_low_confidence_guess() -> None:
    backend = FakeBackend(
        crop_logits=np.array([0.0, 0.0]),
        condition_logits=np.array([0.0, 0.0, 0.0]),
    )
    prediction = make_predictor(backend, ok=0.99).predict(Image.new("RGB", (512, 512)))
    assert prediction.status == "unsupported"
    assert prediction.top_k == []


def test_predictor_rejects_non_images() -> None:
    backend = FakeBackend(np.zeros(2), np.zeros(3))
    with pytest.raises(TypeError):
        make_predictor(backend).predict("not an image")


def test_predictor_info_contract() -> None:
    backend = FakeBackend(np.zeros(2), np.zeros(3))
    info = make_predictor(backend).info
    assert info["num_crops"] == 2
    assert info["num_classes"] == 3
    assert info["backend"] == "fake"
