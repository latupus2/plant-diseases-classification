"""Triton repository generation tests."""

from __future__ import annotations

import json
from pathlib import Path

from omegaconf import OmegaConf

from plant_diseases_classification.export.triton_repo import build_triton_repo


def write_classes_file(tmp_path: Path) -> Path:
    """Write a minimal valid class space so the test does not need the dataset."""
    classes_file = tmp_path / "classes.json"
    classes_file.write_text(
        json.dumps(
            {
                "version": "test",
                "crops": [
                    {"id": "apple", "name_en": "Apple", "name_ru": "Apple"},
                    {"id": "tomato", "name_en": "Tomato", "name_ru": "Tomato"},
                ],
                "conditions": [
                    {
                        "label": "apple___scab",
                        "crop_id": "apple",
                        "condition_id": "scab",
                        "is_healthy": False,
                        "name_en": "Scab",
                        "name_ru": "Scab",
                    },
                    {
                        "label": "tomato___blight",
                        "crop_id": "tomato",
                        "condition_id": "blight",
                        "is_healthy": False,
                        "name_en": "Blight",
                        "name_ru": "Blight",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    return classes_file


def make_config(tmp_path: Path, source: Path) -> OmegaConf:
    classes_file = write_classes_file(tmp_path)
    return OmegaConf.create(
        {
            "data": {"classes_file": str(classes_file), "image_size": 256},
            "model": {"name": "resnet50_twohead", "version": "2026.2"},
            "paths": {
                "triton_repo_dir": str(tmp_path / "repository"),
                "metadata_file": str(tmp_path / "model_metadata.json"),
            },
            "triton": {
                "backend": "onnx",
                "model_name": "plant_disease",
                "platform": "onnxruntime_onnx",
                "max_batch_size": 8,
                "device": "cpu",
                "model_filename": "model.onnx",
            },
            "inference": {
                "input_name": "input",
                "crop_output_name": "crop_logits",
                "condition_output_name": "condition_logits",
            },
            "onnx_model": str(source),
        }
    )


def test_build_triton_repo_writes_config_and_weights(tmp_path: Path) -> None:
    source = tmp_path / "model.onnx"
    source.write_bytes(b"fake onnx payload")
    repository = build_triton_repo(make_config(tmp_path, source))
    model_dir = repository / "plant_disease"
    copied = model_dir / "1" / "model.onnx"
    assert copied.read_bytes() == b"fake onnx payload"
    assert (model_dir / "classes.json").is_file()
    config_text = (model_dir / "config.pbtxt").read_text(encoding="utf-8")
    assert 'name: "plant_disease"' in config_text
    assert 'platform: "onnxruntime_onnx"' in config_text
    assert "dims: [3, 256, 256]" in config_text
    metadata = json.loads((tmp_path / "model_metadata.json").read_text(encoding="utf-8"))
    assert metadata["exports"]["triton_repo"]["backend"] == "onnx"


def test_missing_source_is_rejected(tmp_path: Path) -> None:
    source = tmp_path / "missing.onnx"
    try:
        build_triton_repo(make_config(tmp_path, source))
    except FileNotFoundError:
        pass
    else:
        raise AssertionError("build_triton_repo should reject a missing source model")
