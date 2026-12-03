"""Configuration composition tests: paths, groups and the single entry point."""

from __future__ import annotations

from plant_diseases_classification.config import load_config
from plant_diseases_classification.paths import PROJECT_ROOT


def test_fast_training_config_is_complete() -> None:
    config = load_config("train/fast")
    assert config.training.mode == "fast"
    assert config.data.image_size == 256
    assert config.model.num_crops == 26
    assert config.model.num_conditions == 137
    assert config.training.ema.enabled is True
    assert config.mlflow.tracking_uri == "http://127.0.0.1:8080"
    assert config.paths.project_root == str(PROJECT_ROOT)
    assert config.data.max_images_per_class == 24


def test_full_training_config_uses_every_image() -> None:
    config = load_config("train/full")
    assert config.training.mode == "full"
    assert config.data.max_images_per_class is None
    assert config.data.max_eval_images_per_class is None


def test_inference_configs_select_the_expected_backend() -> None:
    triton = load_config("infer/triton")
    onnx = load_config("infer/onnx")
    assert triton.inference.backend == "triton"
    assert onnx.inference.backend == "onnx"
    assert triton.inference.thresholds.ok == 0.8718


def test_smoke_test_uses_onnx() -> None:
    config = load_config("smoke_test")
    assert config.inference.backend == "onnx"
    assert config.data.image_size == 256


def test_tensorrt_export_config_has_container_defaults() -> None:
    config = load_config("export_tensorrt")
    assert config.export.input_name == "input"
    assert config.export.docker_trtexec.endswith("trtexec")
    assert config.export.min_batch == 1
