"""Temperature scaling and two-head probability composition."""

from __future__ import annotations

from typing import Any, List, Mapping, Sequence

import numpy as np

from plant_diseases_classification.data.labels import ClassSpace
from plant_diseases_classification.inference.types import ClassScore, Prediction


def softmax(logits: np.ndarray, temperature: float = 1.0) -> np.ndarray:
    """Numerically stable softmax with optional temperature scaling."""
    values = np.asarray(logits, dtype=np.float64)
    scale = float(temperature) if temperature and float(temperature) > 0.0 else 1.0
    scaled = values / scale
    shifted = scaled - np.max(scaled)
    exponentiated = np.exp(shifted)
    total = float(exponentiated.sum())
    if total <= 0.0 or not np.isfinite(total):
        return np.ones_like(exponentiated) / exponentiated.size
    return exponentiated / total


def joint_probabilities(
    crop_logits: np.ndarray,
    condition_logits: np.ndarray,
    class_space: ClassSpace,
    *,
    temperature_crop: float,
    temperature_condition: float,
) -> np.ndarray:
    """Combine both heads into one probability per condition.

    The crop head gates each group of conditions, and the condition head is
    renormalized inside that group, which mirrors how the model is evaluated.
    """
    crop_probabilities = softmax(crop_logits, temperature_crop)
    condition_probabilities = softmax(condition_logits, temperature_condition)
    if crop_probabilities.size != class_space.num_crops:
        raise ValueError(
            f"crop head returned {crop_probabilities.size} values, expected {class_space.num_crops}"
        )
    if condition_probabilities.size != class_space.num_conditions:
        raise ValueError(
            "condition head returned "
            f"{condition_probabilities.size} values, expected {class_space.num_conditions}"
        )

    joint = np.zeros(class_space.num_conditions, dtype=np.float64)
    for crop_id, condition_indices in class_space.crop_to_indices.items():
        if not condition_indices:
            continue
        within = condition_probabilities[np.asarray(condition_indices, dtype=np.int64)]
        total = float(within.sum())
        if total > 0.0:
            within = within / total
        crop_index = class_space.crop_index[crop_id]
        joint[np.asarray(condition_indices, dtype=np.int64)] = (
            float(crop_probabilities[crop_index]) * within
        )
    total = float(joint.sum())
    if total > 0.0:
        joint = joint / total
    return joint


def build_prediction(
    probabilities: np.ndarray,
    class_space: ClassSpace,
    *,
    warnings: Sequence[str],
    inference_ms: int,
    model_name: str,
    model_version: str,
    top_k: int,
    thresholds: Mapping[str, Any],
) -> Prediction:
    """Build the serving ``Prediction`` from a condition probability vector.

    The ``uncertain`` and ``ok`` thresholds from ``thresholds`` decide whether
    the result is ``unsupported``, ``uncertain`` or ``ok``; the ``top_k`` most
    likely labels are included.
    """
    values = np.asarray(probabilities, dtype=np.float64).reshape(-1)
    if values.size != class_space.num_conditions:
        raise ValueError(
            f"probability vector has {values.size} entries, expected {class_space.num_conditions}"
        )
    total = float(values.sum())
    if total > 0.0:
        values = values / total
    order = np.argsort(-values)
    best_index = int(order[0])
    best = class_space.conditions[best_index]
    confidence = float(values[best_index])
    crop_id = str(best["crop_id"])
    crop_indices = class_space.crop_to_indices.get(crop_id, [best_index])
    crop_confidence = float(values[np.asarray(crop_indices, dtype=np.int64)].sum())
    condition_confidence = float(confidence / crop_confidence) if crop_confidence > 0.0 else 0.0
    confidence = min(max(confidence, 0.0), 1.0)
    crop_confidence = min(max(crop_confidence, 0.0), 1.0)
    condition_confidence = min(max(condition_confidence, 0.0), 1.0)

    threshold_ok = float(thresholds.get("ok", 0.6))
    threshold_uncertain = float(thresholds.get("uncertain", 0.25))
    if confidence < threshold_uncertain:
        return Prediction(
            status="unsupported",
            label="",
            crop_id="",
            crop_confidence=0.0,
            condition_id="",
            condition_confidence=0.0,
            is_healthy=False,
            confidence=0.0,
            top_k=[],
            warnings=list(warnings),
            inference_ms=int(inference_ms),
            model_name=model_name,
            model_version=model_version,
        )
    status = "ok" if confidence >= threshold_ok else "uncertain"
    limit = max(0, min(int(top_k), values.size))
    scores: List[ClassScore] = [
        ClassScore(
            label=str(class_space.conditions[int(index)]["label"]),
            confidence=float(values[int(index)]),
        )
        for index in order[:limit]
    ]
    return Prediction(
        status=status,
        label=str(best["label"]),
        crop_id=crop_id,
        crop_confidence=crop_confidence,
        condition_id=str(best["condition_id"]),
        condition_confidence=condition_confidence,
        is_healthy=bool(best.get("is_healthy", best["condition_id"] == "healthy")),
        confidence=confidence,
        top_k=scores,
        warnings=list(warnings),
        inference_ms=int(inference_ms),
        model_name=model_name,
        model_version=model_version,
    )
