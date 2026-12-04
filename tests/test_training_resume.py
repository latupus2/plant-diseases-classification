"""Resuming training from a checkpoint and restoring its state."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
import torch
from mlflow.tracking import MlflowClient
from torch import nn

from plant_diseases_classification.training.callbacks import EmaCallback
from plant_diseases_classification.training.mlflow_utils import metric_history, resume_run
from plant_diseases_classification.training.train import _resolve_resume_checkpoint


def test_resolve_resume_checkpoint_is_optional() -> None:
    assert _resolve_resume_checkpoint(None) is None
    assert _resolve_resume_checkpoint("  ") is None


def test_resolve_resume_checkpoint_requires_an_existing_file(tmp_path) -> None:
    with pytest.raises(FileNotFoundError):
        _resolve_resume_checkpoint(str(tmp_path / "missing.ckpt"))


def test_resolve_resume_checkpoint_returns_an_absolute_path(tmp_path) -> None:
    checkpoint = tmp_path / "last.ckpt"
    checkpoint.write_bytes(b"")
    assert _resolve_resume_checkpoint(str(checkpoint)) == checkpoint.resolve()


def test_ema_callback_restores_weights_and_step(tmp_path) -> None:
    model = nn.Linear(3, 2)
    source = {name: torch.ones_like(value) for name, value in model.state_dict().items()}
    checkpoint = tmp_path / "last.ckpt"
    torch.save({"ema_state_dict": source, "global_step": 123}, checkpoint)

    callback = EmaCallback(decay=0.999)
    pl_module = SimpleNamespace(model=model)
    trainer = SimpleNamespace(ckpt_path=str(checkpoint))

    callback.on_fit_start(trainer, pl_module)

    assert callback._step == 123
    assert callback._ema is not None
    for name, value in model.state_dict().items():
        assert torch.equal(callback._ema[name], source[name])


def test_resume_run_reopens_a_finished_run(tmp_path) -> None:
    tracking_uri = f"sqlite:///{(tmp_path / 'mlflow.db').as_posix()}"
    client = MlflowClient(tracking_uri=tracking_uri)
    experiment_id = client.create_experiment("resume-test")
    run_id = client.create_run(experiment_id, run_name="pdc-test").info.run_id
    client.set_terminated(run_id, status="FINISHED")

    cfg = SimpleNamespace(mlflow=SimpleNamespace(tracking_uri=tracking_uri))
    resumed_client, resumed_id = resume_run(cfg, run_id, tags={"resumed": "true"})

    assert resumed_id == run_id
    run = resumed_client.get_run(run_id)
    assert run.info.status == "RUNNING"
    assert run.data.tags["resumed"] == "true"


def test_metric_history_respects_the_step_limit(tmp_path) -> None:
    tracking_uri = f"sqlite:///{(tmp_path / 'mlflow.db').as_posix()}"
    client = MlflowClient(tracking_uri=tracking_uri)
    experiment_id = client.create_experiment("history-test")
    run_id = client.create_run(experiment_id).info.run_id
    for step, value in ((10, 1.0), (20, 2.0), (30, 3.0)):
        client.log_metric(run_id, "val/loss", value, step=step)

    assert metric_history(client, run_id, "val/loss", max_step=20) == [1.0, 2.0]
    assert metric_history(client, run_id, "val/loss") == [1.0, 2.0, 3.0]
