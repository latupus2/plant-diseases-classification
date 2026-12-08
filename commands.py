"""Single command-line entry point for data, training, export and serving."""

from __future__ import annotations

import json
import logging
import signal
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, Optional

import fire

from plant_diseases_classification.config import load_config

LOGGER = logging.getLogger(__name__)


def _overrides(values: tuple[str, ...]) -> list[str]:
    return [str(value) for value in values if str(value).strip()]


def _configure_logging(level: str = "INFO", json_mode: bool = False) -> None:
    from plant_diseases_classification.logging_utils import setup_logging

    setup_logging(level=level, json_mode=json_mode)


def _configure_standard_streams() -> None:
    """Keep Unicode log messages from crashing on legacy Windows consoles."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8", errors="replace")


def prepare_data(force: bool = False, *overrides: str) -> Dict[str, Any]:
    """Download/restore the dataset with DVC and build the manifest."""
    cfg = load_config("prepare_data", _overrides(overrides))
    _configure_logging()
    from plant_diseases_classification.data.download import download_data
    from plant_diseases_classification.data.manifest import prepare_dataset

    download_data(cfg, force=bool(force), require_split=True)
    result = prepare_dataset(cfg)
    return {
        "rows": int(len(result["manifest"])),
        "classes": result["class_space"].num_conditions,
        "crops": result["class_space"].num_crops,
        "stats": result["stats"]["split_counts"],
    }


def fetch_data(
    config_name: str = "fetch_data",
    *overrides: str,
    url: Optional[str] = None,
    archive: Optional[str] = None,
    sha256: Optional[str] = None,
    force: bool = False,
    filter_split: bool = False,
) -> Dict[str, Any]:
    """Download a dataset archive, unpack it and hydrate the local DVC cache."""
    cfg = load_config(config_name, _overrides(overrides))
    _configure_logging()
    from plant_diseases_classification.data.archive import hydrate_dataset

    return hydrate_dataset(
        cfg,
        url=url,
        archive=archive,
        sha256=sha256,
        force=bool(force),
        filter_split=bool(filter_split),
    )


def filter_split(config_name: str = "prepare_data", *overrides: str) -> Dict[str, Any]:
    """Drop split rows whose images are absent from the current dataset."""
    cfg = load_config(config_name, _overrides(overrides))
    _configure_logging()
    from plant_diseases_classification.data.split_filter import filter_split as run_filter

    return run_filter(cfg.data.split_file, cfg.data.raw_dataset, cfg.data.split_file)


def train(
    config_name: str = "train/fast",
    *overrides: str,
    resume: Optional[str] = None,
    run_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Train the ResNet-50 two-head model (fast mode by default).

    Pass ``--resume=artifacts/checkpoints/last.ckpt`` to continue an interrupted
    run and ``--run_id=<mlflow id>`` to keep logging into the same MLflow run.
    """
    cfg = load_config(config_name, _overrides(overrides))
    _configure_logging()
    from plant_diseases_classification.training.train import run_training

    return run_training(cfg, resume=resume, run_id=run_id)


def evaluate(config_name: str = "evaluate", *overrides: str) -> Dict[str, Any]:
    """Evaluate a checkpoint on the frozen test split."""
    cfg = load_config(config_name, _overrides(overrides))
    _configure_logging()
    from plant_diseases_classification.data.labels import load_class_space
    from plant_diseases_classification.training.evaluate import evaluate_checkpoint

    class_space = load_class_space(cfg.data.classes_file)
    metrics = evaluate_checkpoint(cfg, Path(str(cfg.checkpoint)), class_space=class_space)
    return {
        key: metrics[key]
        for key in ("accuracy", "macro_f1", "top3_accuracy", "crop_accuracy", "ece")
    }


def export_onnx(config_name: str = "export_onnx", *overrides: str) -> str:
    """Export the best checkpoint to ONNX."""
    cfg = load_config(config_name, _overrides(overrides))
    _configure_logging()
    from plant_diseases_classification.export.onnx import export_onnx as run_export

    return str(run_export(cfg))


def export_tensorrt(config_name: str = "export_tensorrt", *overrides: str) -> str:
    """Build a TensorRT engine from the exported ONNX model."""
    cfg = load_config(config_name, _overrides(overrides))
    _configure_logging()
    from plant_diseases_classification.export.tensorrt import export_tensorrt as run_export

    return str(run_export(cfg))


def build_triton_repo(config_name: str = "build_triton_repo", *overrides: str) -> str:
    """Create a Triton model repository for ONNX or TensorRT."""
    cfg = load_config(config_name, _overrides(overrides))
    _configure_logging()
    from plant_diseases_classification.export.triton_repo import build_triton_repo as run_build

    return str(run_build(cfg))


def infer(
    config_name: str = "infer/triton",
    image: Optional[str] = None,
    *overrides: str,
) -> Dict[str, Any]:
    """Run one image through Triton (default) or ONNX."""
    cfg = load_config(config_name, _overrides(overrides))
    _configure_logging()
    from plant_diseases_classification.inference.predictor import load_predictor
    from plant_diseases_classification.worker.images import load_image

    image_path = image or cfg.get("image")
    if not image_path:
        raise ValueError("Pass --image=/path/to/leaf.jpg or set image=... in the config")
    predictor = load_predictor(cfg)
    prediction = predictor.predict(load_image(Path(str(image_path))))
    payload = asdict(prediction)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    predictor.close()
    return payload


def serve_worker(config_name: str = "worker", once: bool = False, *overrides: str) -> None:
    """Run the Redis worker that sends uploads to Triton."""
    cfg = load_config(config_name, _overrides(overrides))
    _configure_logging(str(cfg.worker.log_level), bool(cfg.worker.log_json))
    from plant_diseases_classification.worker.config import WorkerConfig
    from plant_diseases_classification.worker.service import WorkerService

    service = WorkerService(WorkerConfig.from_config(cfg.worker), predictor_cfg=cfg)

    def stop(signum, _frame) -> None:
        LOGGER.info("received signal %s; stopping worker", signum)
        service.stop()

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    service.run(once=bool(once))


def smoke_test(
    config_name: str = "smoke_test", image: Optional[str] = None, *overrides: str
) -> Dict[str, Any]:
    """Run the ONNX predictor on one test image to verify the pipeline."""
    cfg = load_config(config_name, _overrides(overrides))
    _configure_logging()
    from plant_diseases_classification.inference.predictor import load_predictor
    from plant_diseases_classification.worker.images import load_image

    image_path = Path(str(image)) if image else _first_test_image(cfg)
    predictor = load_predictor(cfg)
    prediction = predictor.predict(load_image(image_path))
    payload = asdict(prediction)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    predictor.close()
    return payload


def _first_test_image(cfg) -> Path:
    """Pick the first test-split image listed in the manifest."""
    import pandas as pd

    manifest = Path(str(cfg.data.manifest_file))
    raw_dir = Path(str(cfg.data.raw_dataset))
    if not manifest.is_file():
        raise FileNotFoundError(f"Manifest not found: {manifest}. Run `pdc prepare-data` first.")
    frame = pd.read_csv(manifest, dtype=str)
    test_rows = frame[frame["split"] == "test"]
    if test_rows.empty:
        raise ValueError("The manifest has no test rows")
    return raw_dir / str(test_rows.iloc[0]["path"])


def main() -> None:
    """Register every command with Fire and start the CLI."""
    _configure_standard_streams()
    fire.Fire(
        {
            "fetch-data": fetch_data,
            "filter-split": filter_split,
            "prepare-data": prepare_data,
            "train": train,
            "evaluate": evaluate,
            "export-onnx": export_onnx,
            "export-tensorrt": export_tensorrt,
            "build-triton-repo": build_triton_repo,
            "infer": infer,
            "serve-worker": serve_worker,
            "smoke-test": smoke_test,
        }
    )


if __name__ == "__main__":
    main()
