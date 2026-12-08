"""Mapping between the model contract and the backend result contract."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

from plant_diseases_classification.inference.types import Prediction
from plant_diseases_classification.worker.jobs import Job

BACKEND_STATUS = {
    "ok": "completed",
    "uncertain": "unsupported",
    "unsupported": "unsupported",
}
UNSUPPORTED_ERROR = "unsupported: confidence below threshold"


class ResultError(ValueError):
    """Raised when a prediction cannot be represented in the backend contract."""


def _finite_number(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ResultError(f"{field} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise ResultError(f"{field} must be finite")
    return number


def _confidence(value: Any, field: str) -> float:
    return min(max(_finite_number(value, field), 0.0), 1.0)


def _non_empty_string(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ResultError(f"{field} must be a non-empty string")
    return value


def _top_k(prediction: Prediction) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for entry in prediction.top_k or []:
        label = getattr(entry, "label", None)
        confidence = getattr(entry, "confidence", None)
        if label is None and isinstance(entry, (tuple, list)) and len(entry) == 2:
            label, confidence = entry
        items.append(
            {
                "label": _non_empty_string(label, "top_k.label"),
                "confidence": _confidence(confidence, "top_k.confidence"),
            }
        )
    items.sort(key=lambda item: item["confidence"], reverse=True)
    return items


def build_result(
    job: Job,
    prediction: Prediction,
    *,
    model_name: Optional[str] = None,
    model_version: Optional[str] = None,
) -> Dict[str, Any]:
    """Map a model :class:`Prediction` to the backend result contract.

    ``ok`` becomes ``completed``; ``uncertain`` and ``unsupported`` become
    ``unsupported`` with a ``null`` prediction and an explanatory error.
    """
    backend_status = BACKEND_STATUS.get(prediction.status)
    if backend_status is None:
        raise ResultError(f"unknown prediction status: {prediction.status!r}")
    message: Dict[str, Any] = {
        "request_id": job.request_id,
        "status": backend_status,
        "model": {
            "name": str(model_name or prediction.model_name or "unknown"),
            "version": str(model_version or prediction.model_version or "unknown"),
        },
        "inference_ms": int(prediction.inference_ms or 0),
    }
    if backend_status == "unsupported":
        message["prediction"] = None
        message["top_k"] = []
        message["error"] = UNSUPPORTED_ERROR
        return message

    label = _non_empty_string(prediction.label, "prediction.label")
    crop_id = _non_empty_string(prediction.crop_id, "prediction.crop.id")
    condition_id = _non_empty_string(prediction.condition_id, "prediction.condition.id")
    message["prediction"] = {
        "label": label,
        "crop": {
            "id": crop_id,
            "confidence": _confidence(prediction.crop_confidence, "prediction.crop.confidence"),
        },
        "condition": {
            "id": condition_id,
            "is_healthy": bool(prediction.is_healthy),
            "confidence": _confidence(
                prediction.condition_confidence, "prediction.condition.confidence"
            ),
        },
        "confidence": _confidence(prediction.confidence, "prediction.confidence"),
    }
    message["top_k"] = _top_k(prediction)
    return message


def build_failure(
    job: Job,
    error: Any,
    *,
    model_name: Optional[str] = None,
    model_version: Optional[str] = None,
    inference_ms: int = 0,
) -> Dict[str, Any]:
    """Build the ``failed`` result message for a permanently failed job."""
    return {
        "request_id": job.request_id,
        "status": "failed",
        "model": {
            "name": str(model_name or "unknown"),
            "version": str(model_version or "unknown"),
        },
        "error": str(error).strip() or "inference failed",
        "inference_ms": int(inference_ms),
    }
