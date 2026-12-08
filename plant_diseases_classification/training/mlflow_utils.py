"""Thin MLflow helpers built on the tracking client API."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

import mlflow
from mlflow.entities import Param
from mlflow.tracking import MlflowClient
from omegaconf import DictConfig, OmegaConf

LOGGER = logging.getLogger(__name__)


def flatten_params(values: Mapping[str, Any], prefix: str = "") -> Dict[str, str]:
    """Flatten a nested config into dotted ``name -> string`` params."""
    flattened: Dict[str, str] = {}
    for key, value in values.items():
        name = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, Mapping):
            flattened.update(flatten_params(value, name))
        elif isinstance(value, (list, tuple)):
            flattened[name] = ",".join(str(item) for item in value)
        elif value is None:
            flattened[name] = "null"
        else:
            flattened[name] = str(value)
    return flattened


def create_run(
    cfg: DictConfig,
    run_name: str,
    tags: Optional[Mapping[str, str]] = None,
) -> tuple[MlflowClient, str]:
    """Create (or reuse) the MLflow experiment and start a new run.

    Logs the resolved Hydra config and its flattened parameters, and returns
    the tracking client together with the new run id.
    """
    tracking_uri = str(cfg.mlflow.tracking_uri)
    mlflow.set_tracking_uri(tracking_uri)
    experiment_name = str(cfg.mlflow.experiment_name)
    experiment = mlflow.get_experiment_by_name(experiment_name)
    client = MlflowClient(tracking_uri=tracking_uri)
    if experiment is None:
        experiment_id = mlflow.create_experiment(experiment_name)
    else:
        experiment_id = experiment.experiment_id
    run = client.create_run(
        experiment_id=experiment_id,
        run_name=run_name,
        tags={key: str(value) for key, value in (tags or {}).items()},
    )
    run_id = run.info.run_id
    config = OmegaConf.to_container(cfg, resolve=True)
    try:
        client.log_dict(run_id, config, "config.yaml")
        params = [Param(str(key), str(value)) for key, value in flatten_params(config).items()]
        client.log_batch(run_id, params=params)
    except Exception:
        LOGGER.exception("failed to log the Hydra configuration to MLflow")
    return client, run_id


def resume_run(
    cfg: DictConfig,
    run_id: str,
    tags: Optional[Mapping[str, str]] = None,
) -> tuple[MlflowClient, str]:
    """Reattach to an existing MLflow run and mark it as running again."""
    tracking_uri = str(cfg.mlflow.tracking_uri)
    mlflow.set_tracking_uri(tracking_uri)
    client = MlflowClient(tracking_uri=tracking_uri)
    run = client.get_run(run_id)
    if run.info.status != "RUNNING":
        client.update_run(run_id, status="RUNNING")
    for key, value in (tags or {}).items():
        client.set_tag(run_id, key, str(value))
    return client, run_id


def metric_history(
    client: MlflowClient,
    run_id: str,
    key: str,
    *,
    max_step: Optional[int] = None,
) -> list[float]:
    """Return a metric's values ordered by step, optionally up to ``max_step``."""
    points = sorted(client.get_metric_history(run_id, key), key=lambda point: point.step)
    if max_step is not None:
        points = [point for point in points if point.step <= max_step]
    return [float(point.value) for point in points]


def log_metrics(
    client: MlflowClient,
    run_id: str,
    metrics: Mapping[str, Any],
    *,
    step: int = 0,
) -> None:
    """Log numeric metrics in one batch, ignoring non-numeric values."""
    for key, value in metrics.items():
        if isinstance(value, bool):
            client.log_metric(run_id, key, float(value), step=step)
        elif isinstance(value, (int, float)):
            client.log_metric(run_id, key, float(value), step=step)


def log_artifacts(
    client: MlflowClient,
    run_id: str,
    paths: list[Path],
    artifact_path: str,
) -> None:
    """Log each existing file in ``paths`` under ``artifact_path``."""
    for path in paths:
        if path.exists():
            client.log_artifact(run_id, str(path), artifact_path=artifact_path)


def log_directory(
    client: MlflowClient,
    run_id: str,
    directory: Path,
    artifact_path: str,
) -> None:
    """Log an entire directory as MLflow artifacts if it exists."""
    if directory.exists():
        client.log_artifacts(run_id, str(directory), artifact_path=artifact_path)


def finish_run(client: MlflowClient, run_id: str, status: str = "FINISHED") -> None:
    """Terminate the run with the given status, logging any failure."""
    try:
        client.set_terminated(run_id, status=status)
    except Exception:
        LOGGER.exception("failed to finish the MLflow run")
