"""Test-set evaluation and model-card generation."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, Optional

import numpy as np
import torch
from omegaconf import DictConfig
from torch.utils.data import DataLoader

from plant_diseases_classification.data.labels import ClassSpace, load_class_space
from plant_diseases_classification.data.manifest import make_dataset, seed_worker
from plant_diseases_classification.models.resnet50_twohead import load_model_from_checkpoint
from plant_diseases_classification.paths import ensure_directory
from plant_diseases_classification.training.metadata import (
    build_metadata,
    read_metadata,
    write_metadata,
)
from plant_diseases_classification.training.metrics import (
    compute_classification_metrics,
    top_confusions,
)
from plant_diseases_classification.training.mlflow_utils import log_artifacts, log_metrics
from plant_diseases_classification.training.plots import save_test_plots, save_top_confusions

LOGGER = logging.getLogger(__name__)


def select_device(cfg: DictConfig) -> torch.device:
    """Resolve ``cfg.device`` to CUDA when requested or available, else CPU."""
    requested = str(cfg.get("device", "auto")).lower()
    if requested == "cuda" or (requested == "auto" and torch.cuda.is_available()):
        return torch.device("cuda")
    return torch.device("cpu")


def collect_test_predictions(
    cfg: DictConfig,
    class_space: ClassSpace,
    checkpoint: Path,
) -> Dict[str, np.ndarray]:
    """Run the checkpoint over the test split and collect raw predictions."""
    device = select_device(cfg)
    model = load_model_from_checkpoint(
        checkpoint,
        num_crops=class_space.num_crops,
        num_conditions=class_space.num_conditions,
        image_size=int(cfg.model.image_size),
        dropout_crop=float(cfg.model.dropout_crop),
        dropout_condition=float(cfg.model.dropout_condition),
        gem_p=float(cfg.model.gem_p),
        prefer_ema=True,
        device=str(device),
    )
    dataset = make_dataset(cfg, class_space, split="test", training=False)
    loader = DataLoader(
        dataset,
        batch_size=int(cfg.data.batch_size),
        shuffle=False,
        num_workers=int(cfg.data.num_workers),
        pin_memory=device.type == "cuda",
        persistent_workers=int(cfg.data.num_workers) > 0,
        worker_init_fn=seed_worker,
    )
    condition_probabilities = []
    condition_targets = []
    crop_targets = []
    crop_predictions = []
    with torch.inference_mode():
        for batch in loader:
            images = batch["image"].to(device, non_blocking=True)
            crop_logits, condition_logits, _ = model(images)
            condition_probabilities.append(
                torch.softmax(condition_logits.float(), dim=-1).cpu().numpy()
            )
            crop_targets.append(batch["crop_target"].numpy())
            crop_predictions.append(crop_logits.argmax(dim=-1).cpu().numpy())
            condition_targets.append(batch["condition_target"].numpy())
    return {
        "condition_probabilities": np.concatenate(condition_probabilities, axis=0),
        "condition_targets": np.concatenate(condition_targets, axis=0),
        "crop_targets": np.concatenate(crop_targets, axis=0),
        "crop_predictions": np.concatenate(crop_predictions, axis=0),
    }


def evaluate_checkpoint(
    cfg: DictConfig,
    checkpoint: Path,
    *,
    class_space: Optional[ClassSpace] = None,
    client=None,
    run_id: Optional[str] = None,
    write_model_card: bool = True,
    preserve_exports: bool = True,
) -> Dict[str, Any]:
    """Evaluate a checkpoint and write metrics, plots and the model metadata.

    With ``write_model_card`` the model metadata is refreshed (optionally
    keeping existing export entries for the same checkpoint); when ``client``
    and ``run_id`` are given the metrics and artifacts are also logged to MLflow.
    """
    checkpoint_path = Path(checkpoint)
    if not checkpoint_path.is_file():
        raise FileNotFoundError(f"Checkpoint not found: {checkpoint_path}")
    space = class_space or load_class_space(cfg.data.classes_file)
    LOGGER.info("evaluating %s on the test split", checkpoint_path)
    predictions = collect_test_predictions(cfg, space, checkpoint_path)
    condition_probabilities = predictions["condition_probabilities"]
    condition_targets = predictions["condition_targets"]
    condition_predictions = condition_probabilities.argmax(axis=1)
    metrics = compute_classification_metrics(
        condition_targets,
        condition_predictions,
        condition_probabilities,
        crop_targets=predictions["crop_targets"],
        crop_predictions=predictions["crop_predictions"],
        labels=space.labels,
        crop_ids=space.crop_ids,
        class_crop_ids=[item["crop_id"] for item in space.conditions],
    )
    confusion = metrics.pop("confusion_matrix")
    metrics["top_confusions"] = top_confusions(confusion, space.labels)
    metrics["class_space_version"] = space.version
    metrics["checkpoint"] = str(checkpoint_path)

    plots_dir = ensure_directory(Path(cfg.paths.plots_dir))
    artifacts = save_test_plots({**metrics, "confusion_matrix": confusion}, space.labels, plots_dir)
    confusion_plot = save_top_confusions(metrics, plots_dir)
    if confusion_plot is not None:
        artifacts.append(confusion_plot)

    metrics_file = ensure_directory(Path(cfg.paths.artifacts_dir)) / "test_metrics.json"
    confusion_file = metrics_file.parent / "confusion_matrix.csv"
    with metrics_file.open("w", encoding="utf-8") as handle:
        json.dump(metrics, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    np.savetxt(
        confusion_file,
        confusion,
        delimiter=",",
        fmt="%d",
        header=",".join(space.labels),
        comments="",
    )
    artifacts.extend([metrics_file, confusion_file])

    if write_model_card:
        metadata_path = Path(cfg.paths.metadata_file)
        existing = read_metadata(metadata_path)
        metadata = build_metadata(
            cfg,
            space,
            metrics=metrics,
            checkpoint=str(checkpoint_path),
        )
        existing_checkpoint = existing.get("checkpoint")
        same_checkpoint = bool(existing_checkpoint) and (
            Path(str(existing_checkpoint)).resolve() == checkpoint_path.resolve()
        )
        if preserve_exports and existing.get("exports") and same_checkpoint:
            metadata["exports"] = existing["exports"]
        write_metadata(metadata, metadata_path)

    if client is not None and run_id:
        log_metrics(
            client,
            run_id,
            {
                "test/accuracy": metrics["accuracy"],
                "test/macro_f1": metrics["macro_f1"],
                "test/top3_accuracy": metrics["top3_accuracy"],
                "test/crop_accuracy": metrics["crop_accuracy"],
                "test/ece": metrics["ece"],
            },
        )
        log_artifacts(client, run_id, artifacts, "evaluation")
    LOGGER.info(
        "test metrics: accuracy=%.4f macro_f1=%.4f top3=%.4f crop_accuracy=%.4f ece=%.4f",
        metrics["accuracy"],
        metrics["macro_f1"],
        metrics["top3_accuracy"],
        metrics["crop_accuracy"],
        metrics["ece"],
    )
    return metrics
