"""Tests for the backend <-> worker result contract."""

from __future__ import annotations

import json

import pytest

from plant_diseases_classification.inference.types import ClassScore, Prediction
from plant_diseases_classification.worker.jobs import Job, JobError, parse_job
from plant_diseases_classification.worker.results import ResultError, build_failure, build_result


def make_job() -> Job:
    return Job(
        request_id="5f6a7b8c-9d0e-4f1a-8b2c-3d4e5f6a7b8c",
        path="uploads/5f6a7b8c-9d0e-4f1a-8b2c-3d4e5f6a7b8c.jpg",
        format="jpg",
        width=512,
        height=512,
        created_at="2026-11-18T10:00:00.000Z",
    )


def make_prediction(**overrides) -> Prediction:
    values = {
        "status": "ok",
        "label": "tomato___late_blight",
        "crop_id": "tomato",
        "crop_confidence": 0.99,
        "condition_id": "late_blight",
        "condition_confidence": 0.93,
        "is_healthy": False,
        "confidence": 0.92,
        "top_k": [
            ClassScore(label="tomato___late_blight", confidence=0.92),
            ClassScore(label="tomato___early_blight", confidence=0.05),
        ],
        "warnings": [],
        "inference_ms": 184,
        "model_name": "resnet50_twohead",
        "model_version": "2026.2",
    }
    values.update(overrides)
    return Prediction(**values)


def test_parse_job_accepts_backend_message() -> None:
    raw = json.dumps(
        {
            "request_id": "5f6a7b8c-9d0e-4f1a-8b2c-3d4e5f6a7b8c",
            "path": "/data/uploads/5f6a7b8c-9d0e-4f1a-8b2c-3d4e5f6a7b8c.jpg",
            "format": "jpg",
            "width": 512,
            "height": 512,
            "created_at": "2026-11-18T10:00:00.000Z",
        }
    )
    job = parse_job(raw)
    assert job.width == 512
    assert job.format == "jpg"


def test_parse_job_rejects_invalid_messages() -> None:
    with pytest.raises(JobError):
        parse_job("not json")
    with pytest.raises(JobError):
        parse_job(json.dumps({"request_id": "bad", "path": "/tmp/a.jpg"}))
    with pytest.raises(JobError):
        parse_job(
            json.dumps(
                {
                    "request_id": make_job().request_id,
                    "path": "/tmp/a.png",
                    "format": "png",
                }
            )
        )


def test_build_result_matches_backend_contract() -> None:
    result = build_result(make_job(), make_prediction())
    assert result["status"] == "completed"
    assert result["prediction"]["crop"]["id"] == "tomato"
    assert result["prediction"]["condition"]["is_healthy"] is False
    assert result["top_k"][0]["label"] == "tomato___late_blight"
    assert result["model"] == {"name": "resnet50_twohead", "version": "2026.2"}


def test_uncertain_prediction_becomes_unsupported() -> None:
    result = build_result(make_job(), make_prediction(status="uncertain"))
    assert result["status"] == "unsupported"
    assert result["prediction"] is None
    assert result["top_k"] == []
    assert "confidence below threshold" in result["error"]


def test_invalid_prediction_is_rejected() -> None:
    with pytest.raises(ResultError):
        build_result(make_job(), make_prediction(label=""))


def test_failure_payload() -> None:
    result = build_failure(make_job(), "cannot decode image", inference_ms=3)
    assert result["status"] == "failed"
    assert result["error"] == "cannot decode image"
    assert result["inference_ms"] == 3
