"""Serving contracts shared by the CLI, Triton client and Redis worker."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List


class ModelError(RuntimeError):
    """Raised when an image cannot be scored by the serving backend."""


@dataclass(frozen=True)
class ClassScore:
    label: str
    confidence: float


@dataclass
class Prediction:
    status: str
    label: str
    crop_id: str
    crop_confidence: float
    condition_id: str
    condition_confidence: float
    is_healthy: bool
    confidence: float
    top_k: List[ClassScore] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    inference_ms: int = 0
    model_name: str = ""
    model_version: str = ""
