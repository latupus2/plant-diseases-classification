"""PyTorch Lightning training entry point."""

from __future__ import annotations

import logging
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

import lightning as pl
from lightning.pytorch.callbacks import EarlyStopping, LearningRateMonitor, ModelCheckpoint
from lightning.pytorch.loggers import MLFlowLogger
from omegaconf import DictConfig

from plant_diseases_classification.data.datamodule import PlantDiseaseDataModule
from plant_diseases_classification.data.download import download_data
from plant_diseases_classification.data.labels import load_class_space
from plant_diseases_classification.data.manifest import prepare_dataset
from plant_diseases_classification.models.lightning_module import PlantDiseaseModule
from plant_diseases_classification.paths import ensure_directory
from plant_diseases_classification.training.callbacks import EmaCallback, PlotHistoryCallback
from plant_diseases_classification.training.evaluate import evaluate_checkpoint
from plant_diseases_classification.training.metadata import git_commit_id, git_is_dirty
from plant_diseases_classification.training.mlflow_utils import (
    create_run,
    finish_run,
    log_artifacts,
    resume_run,
)

LOGGER = logging.getLogger(__name__)


def _ensure_data(cfg: DictConfig) -> None:
    """Download the dataset and build the manifest if it is not present."""
    download_data(cfg)
    classes_file = Path(cfg.data.classes_file)
    manifest_file = Path(cfg.data.manifest_file)
    if not classes_file.is_file() or not manifest_file.is_file():
        LOGGER.info("class space or manifest is missing; preparing the dataset")
        prepare_dataset(cfg)


def _copy_checkpoint(source: str, destination: Path) -> Path:
    """Copy a checkpoint unless source and destination are the same file."""
    source_path = Path(source).resolve()
    destination = Path(destination)
    if source_path == destination.resolve():
        return destination
    ensure_directory(destination.parent)
    shutil.copy2(source_path, destination)
    return destination


def _resolve_resume_checkpoint(value: Optional[str]) -> Optional[Path]:
    """Return an absolute checkpoint path or ``None`` when resume is disabled."""
    if value is None or not str(value).strip():
        return None
    path = Path(str(value)).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"Resume checkpoint not found: {path}")
    return path.resolve()


def run_training(
    cfg: DictConfig,
    resume: Optional[str] = None,
    run_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Train the two-head model and evaluate the best checkpoint.

    Validates the class counts, creates or resumes an MLflow run, fits with the
    configured callbacks, copies ``best.ckpt``/``last.ckpt`` and returns the test
    metrics produced by :func:`evaluate_checkpoint`.
    """
    pl.seed_everything(int(cfg.training.seed), workers=True)
    _ensure_data(cfg)
    class_space = load_class_space(cfg.data.classes_file)
    if int(cfg.model.num_crops) != class_space.num_crops:
        raise ValueError(
            f"model.num_crops={cfg.model.num_crops} does not match classes.json "
            f"({class_space.num_crops})"
        )
    if int(cfg.model.num_conditions) != class_space.num_conditions:
        raise ValueError(
            f"model.num_conditions={cfg.model.num_conditions} does not match classes.json "
            f"({class_space.num_conditions})"
        )

    resume_value = resume if resume is not None else cfg.training.get("resume")
    run_id_value = run_id if run_id is not None else cfg.training.get("run_id")
    resume_path = _resolve_resume_checkpoint(str(resume_value) if resume_value else None)
    if run_id_value and resume_path is None:
        raise ValueError("run_id requires a resume checkpoint")
    if resume_path is not None:
        LOGGER.info("resuming training from %s", resume_path)

    run_name = f"{cfg.training.run_name_prefix}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    tags = {
        "git_commit": git_commit_id(),
        "git_dirty": str(git_is_dirty()).lower(),
        "mode": str(cfg.training.mode),
        "framework": "pytorch-lightning",
    }
    if resume_path is not None:
        tags["resumed"] = "true"
        tags["resumed_from"] = str(resume_path)
    if run_id_value:
        client, run_id = resume_run(cfg, str(run_id_value), tags=tags)
        run_name = client.get_run(run_id).info.run_name or run_name
    else:
        client, run_id = create_run(cfg, run_name, tags=tags)
    logger = MLFlowLogger(
        experiment_name=str(cfg.mlflow.experiment_name),
        tracking_uri=str(cfg.mlflow.tracking_uri),
        run_name=run_name,
        run_id=run_id,
        log_model=False,
    )

    callbacks = [
        *(
            [EmaCallback(decay=float(cfg.training.ema.decay))]
            if bool(cfg.training.ema.enabled)
            else []
        ),
        ModelCheckpoint(
            dirpath=str(ensure_directory(Path(cfg.paths.checkpoints_dir))),
            filename="resnet50-twohead-epoch{epoch:02d}-val-f1{val/macro_f1:.4f}",
            monitor=str(cfg.trainer.monitor_metric),
            mode=str(cfg.trainer.monitor_mode),
            save_top_k=1,
            save_last=True,
            auto_insert_metric_name=False,
            verbose=True,
        ),
        EarlyStopping(
            monitor=str(cfg.trainer.monitor_metric),
            mode=str(cfg.trainer.monitor_mode),
            patience=int(cfg.trainer.early_stopping_patience),
            min_delta=0.0,
        ),
        LearningRateMonitor(logging_interval="epoch"),
        PlotHistoryCallback(
            plots_dir=Path(cfg.paths.plots_dir),
            run_id=run_id,
            tracking_uri=str(cfg.mlflow.tracking_uri),
        ),
    ]

    module = PlantDiseaseModule(
        num_crops=class_space.num_crops,
        num_conditions=class_space.num_conditions,
        image_size=int(cfg.model.image_size),
        dropout_crop=float(cfg.model.dropout_crop),
        dropout_condition=float(cfg.model.dropout_condition),
        gem_p=float(cfg.model.gem_p),
        learning_rate=float(cfg.training.optimizer.learning_rate),
        weight_decay=float(cfg.training.optimizer.weight_decay),
        betas=tuple(float(value) for value in cfg.training.optimizer.betas),
        crop_weight=float(cfg.training.loss.crop_weight),
        condition_weight=float(cfg.training.loss.condition_weight),
        label_smoothing=float(cfg.training.loss.label_smoothing),
        max_epochs=int(cfg.trainer.max_epochs),
    )
    datamodule = PlantDiseaseDataModule(cfg, class_space)
    trainer = pl.Trainer(
        max_epochs=int(cfg.trainer.max_epochs),
        accelerator=str(cfg.trainer.accelerator),
        devices=int(cfg.trainer.devices),
        precision=str(cfg.trainer.precision),
        gradient_clip_val=float(cfg.trainer.gradient_clip_val),
        accumulate_grad_batches=int(cfg.trainer.accumulate_grad_batches),
        log_every_n_steps=int(cfg.trainer.log_every_n_steps),
        val_check_interval=float(cfg.trainer.val_check_interval),
        limit_train_batches=float(cfg.trainer.limit_train_batches),
        limit_val_batches=float(cfg.trainer.limit_val_batches),
        enable_progress_bar=bool(cfg.trainer.enable_progress_bar),
        enable_model_summary=bool(cfg.trainer.enable_model_summary),
        deterministic=bool(cfg.trainer.deterministic),
        default_root_dir=str(cfg.paths.artifacts_dir),
        logger=logger,
        callbacks=callbacks,
    )

    checkpoint_callback = next(
        callback for callback in callbacks if isinstance(callback, ModelCheckpoint)
    )
    try:
        trainer.fit(
            module,
            datamodule=datamodule,
            ckpt_path=str(resume_path) if resume_path is not None else None,
        )
        source_checkpoint = (
            checkpoint_callback.best_model_path or checkpoint_callback.last_model_path
        )
        if not source_checkpoint:
            raise RuntimeError("training finished without a checkpoint")
        best_checkpoint = _copy_checkpoint(
            source_checkpoint, Path(cfg.paths.checkpoints_dir) / "best.ckpt"
        )
        if checkpoint_callback.last_model_path:
            _copy_checkpoint(
                checkpoint_callback.last_model_path,
                Path(cfg.paths.checkpoints_dir) / "last.ckpt",
            )
        metrics = evaluate_checkpoint(
            cfg,
            best_checkpoint,
            class_space=class_space,
            client=client,
            run_id=run_id,
            preserve_exports=False,
        )
        metadata_file = Path(cfg.paths.metadata_file)
        log_artifacts(client, run_id, [metadata_file], "model")
        finish_run(client, run_id)
        LOGGER.info("best checkpoint: %s", best_checkpoint)
        return metrics
    except Exception:
        finish_run(client, run_id, status="FAILED")
        raise
