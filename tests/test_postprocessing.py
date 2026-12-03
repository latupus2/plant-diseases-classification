"""Tests for temperature scaling and two-head postprocessing."""

from __future__ import annotations

import numpy as np
import pytest
from omegaconf import OmegaConf

from plant_diseases_classification.data.labels import ClassSpace
from plant_diseases_classification.inference.postprocessing import (
    build_prediction,
    joint_probabilities,
    softmax,
)


def make_class_space() -> ClassSpace:
    crops = [
        {"id": "apple", "name_en": "Apple", "name_ru": "Apple"},
        {"id": "tomato", "name_en": "Tomato", "name_ru": "Tomato"},
    ]
    conditions = [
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
    ]
    return ClassSpace(version="test", crops=crops, conditions=conditions)


def test_softmax_is_stable_and_sums_to_one() -> None:
    probabilities = softmax(np.array([1000.0, 1001.0, 999.0]), temperature=2.0)
    assert probabilities.shape == (3,)
    assert np.isclose(probabilities.sum(), 1.0)


def test_joint_probabilities_use_crop_gate() -> None:
    space = make_class_space()
    joint = joint_probabilities(
        np.array([4.0, 0.0]),
        np.array([0.0, 0.0, 5.0]),
        space,
        temperature_crop=1.0,
        temperature_condition=1.0,
    )
    assert np.isclose(joint.sum(), 1.0)
    assert np.isclose(joint[0], joint[1])
    assert joint[0] > joint[2] > 0.0


def test_build_prediction_returns_top_k_and_confidence() -> None:
    space = make_class_space()
    probabilities = np.array([0.05, 0.1, 0.85])
    prediction = build_prediction(
        probabilities,
        space,
        warnings=["blurry"],
        inference_ms=12,
        model_name="test",
        model_version="1",
        top_k=2,
        thresholds={"ok": 0.5, "uncertain": 0.2},
    )
    assert prediction.status == "ok"
    assert prediction.label == "tomato___late_blight"
    assert prediction.crop_id == "tomato"
    assert prediction.is_healthy is False
    assert len(prediction.top_k) == 2
    assert prediction.top_k[0].label == "tomato___late_blight"


def test_build_prediction_marks_low_confidence_as_unsupported() -> None:
    space = make_class_space()
    prediction = build_prediction(
        np.array([0.34, 0.33, 0.33]),
        space,
        warnings=[],
        inference_ms=1,
        model_name="test",
        model_version="1",
        top_k=3,
        thresholds={"ok": 0.5, "uncertain": 0.5},
    )
    assert prediction.status == "unsupported"
    assert prediction.top_k == []


def test_prediction_config_mapping() -> None:
    config = OmegaConf.create({"ok": 0.9, "uncertain": 0.5})
    prediction = build_prediction(
        np.array([0.1, 0.1, 0.8]),
        make_class_space(),
        warnings=[],
        inference_ms=1,
        model_name="test",
        model_version="1",
        top_k=3,
        thresholds=config,
    )
    assert prediction.status == "uncertain"


def test_invalid_probability_length_is_rejected() -> None:
    with pytest.raises(ValueError):
        build_prediction(
            np.array([1.0]),
            make_class_space(),
            warnings=[],
            inference_ms=1,
            model_name="test",
            model_version="1",
            top_k=3,
            thresholds={"ok": 0.5, "uncertain": 0.2},
        )
