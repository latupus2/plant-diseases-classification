"""Lightning callbacks: EMA weights and training-curve plots."""

from __future__ import annotations

import logging
from collections import OrderedDict
from pathlib import Path
from typing import Any, Dict, List, Optional

import lightning as pl
import torch
from lightning.pytorch.callbacks import Callback
from lightning.pytorch.utilities.rank_zero import rank_zero_only

from plant_diseases_classification.training.metadata import git_commit_id
from plant_diseases_classification.training.plots import save_training_history

LOGGER = logging.getLogger(__name__)

HISTORY_METRICS = {
    "train_loss": "train/loss",
    "val_loss": "val/loss",
    "val_macro_f1": "val/macro_f1",
    "val_accuracy": "val/accuracy",
    "val_top3": "val/top3",
    "val_crop_accuracy": "val/crop_accuracy",
}


class EmaCallback(Callback):
    """Exponential moving average of the model weights.

    The average is stored in every checkpoint as ``ema_state_dict`` (without
    Lightning's ``model.`` prefix). Export and evaluation prefer those weights.
    During validation the EMA weights are temporarily swapped in so the
    monitored metric reflects the weights that will be served.  A warm-up
    schedule keeps the average close to the live weights during short runs.
    """

    def __init__(self, decay: float = 0.999) -> None:
        super().__init__()
        self.decay = float(decay)
        self._step = 0
        self._ema: Optional[OrderedDict[str, torch.Tensor]] = None
        self._live: Optional[OrderedDict[str, torch.Tensor]] = None

    def _model_state(self, pl_module: pl.LightningModule) -> OrderedDict[str, torch.Tensor]:
        """Clone the underlying model's state dict."""
        return OrderedDict(
            (name, value.detach().clone()) for name, value in pl_module.model.state_dict().items()
        )

    def on_fit_start(self, trainer: pl.Trainer, pl_module: pl.LightningModule) -> None:
        self._ema = self._model_state(pl_module)
        self._restore_checkpoint_state(trainer, pl_module)

    def _restore_checkpoint_state(self, trainer: pl.Trainer, pl_module: pl.LightningModule) -> None:
        """Load EMA weights from the resumed checkpoint when they match the model."""
        checkpoint_path = getattr(trainer, "ckpt_path", None)
        if not checkpoint_path:
            return
        path = Path(str(checkpoint_path))
        try:
            checkpoint = torch.load(path, map_location="cpu", weights_only=False)
        except Exception:
            LOGGER.exception("failed to read EMA weights from %s", path)
            return
        ema_state = checkpoint.get("ema_state_dict")
        if not ema_state:
            LOGGER.warning("checkpoint %s has no EMA weights; using live weights", path)
            return
        live = self._model_state(pl_module)
        if set(ema_state) != set(live):
            LOGGER.warning("EMA weights in %s do not match the model; using live weights", path)
            return
        self._ema = OrderedDict(
            (
                name,
                ema_state[name].to(device=live[name].device, dtype=live[name].dtype),
            )
            for name in live
        )
        self._step = int(checkpoint.get("global_step") or 0)
        LOGGER.info("restored EMA weights from %s at step %d", path, self._step)

    def on_train_batch_end(
        self,
        trainer: pl.Trainer,
        pl_module: pl.LightningModule,
        outputs: Any,
        batch: Any,
        batch_idx: int,
    ) -> None:
        """Update the EMA with a warm-up decay after every training batch."""
        if self._ema is None:
            return
        self._step += 1
        decay = min(self.decay, (1.0 + self._step) / (10.0 + self._step))
        with torch.no_grad():
            for name, value in pl_module.model.state_dict().items():
                averaged = self._ema[name]
                if averaged.dtype.is_floating_point:
                    averaged.mul_(decay).add_(value.detach(), alpha=1.0 - decay)
                else:
                    averaged.copy_(value.detach())

    def _swap_in(self, pl_module: pl.LightningModule) -> None:
        """Temporarily replace the live weights with the EMA weights."""
        if self._ema is None:
            return
        self._live = self._model_state(pl_module)
        pl_module.model.load_state_dict(self._ema, strict=True)

    def _swap_out(self, pl_module: pl.LightningModule) -> None:
        """Restore the live weights saved by :meth:`_swap_in`."""
        if self._live is None:
            return
        pl_module.model.load_state_dict(self._live, strict=True)
        self._live = None

    def on_validation_start(self, trainer: pl.Trainer, pl_module: pl.LightningModule) -> None:
        self._swap_in(pl_module)

    def on_validation_end(self, trainer: pl.Trainer, pl_module: pl.LightningModule) -> None:
        self._swap_out(pl_module)

    def on_save_checkpoint(
        self,
        trainer: pl.Trainer,
        pl_module: pl.LightningModule,
        checkpoint: Dict[str, Any],
    ) -> None:
        if self._ema is not None:
            checkpoint["ema_state_dict"] = {
                name: value.detach().cpu() for name, value in self._ema.items()
            }

    def state_dict(self) -> Dict[str, Any]:
        """EMA state is saved in the checkpoint, not in Lightning's state."""
        return {}


class PlotHistoryCallback(Callback):
    """Collect epoch metrics and write loss/metric plots after training."""

    def __init__(
        self,
        plots_dir: Path,
        run_id: Optional[str] = None,
        tracking_uri: Optional[str] = None,
    ) -> None:
        super().__init__()
        self.plots_dir = Path(plots_dir)
        self.run_id = run_id
        self.tracking_uri = tracking_uri
        self.history: Dict[str, List[float]] = {
            "train_loss": [],
            "val_loss": [],
            "val_macro_f1": [],
            "val_accuracy": [],
            "val_top3": [],
            "val_crop_accuracy": [],
            "learning_rate": [],
        }
        self.artifacts: List[Path] = []

    @staticmethod
    def _value(metrics: Dict[str, Any], key: str) -> Optional[float]:
        value = metrics.get(key)
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _append(self, key: str, value: Optional[float]) -> None:
        if value is not None:
            self.history[key].append(value)

    def on_fit_start(self, trainer: pl.Trainer, pl_module: pl.LightningModule) -> None:
        """Restore earlier epoch metrics when a training run is resumed."""
        if not self.run_id or not self.tracking_uri or any(self.history.values()):
            return
        from mlflow.tracking import MlflowClient

        from plant_diseases_classification.training.mlflow_utils import metric_history

        try:
            client = MlflowClient(tracking_uri=self.tracking_uri)
            for history_key, metric_key in HISTORY_METRICS.items():
                values = metric_history(
                    client,
                    self.run_id,
                    metric_key,
                    max_step=int(trainer.global_step),
                )
                if values:
                    self.history[history_key] = values
        except Exception:
            LOGGER.exception("failed to restore the training history from MLflow")

    def on_validation_end(self, trainer: pl.Trainer, pl_module: pl.LightningModule) -> None:
        """Record the epoch metrics and learning rate for the plots."""
        if trainer.sanity_checking:
            return
        metrics = trainer.callback_metrics
        self._append("train_loss", self._value(metrics, "train/loss"))
        self._append("val_loss", self._value(metrics, "val/loss"))
        self._append("val_macro_f1", self._value(metrics, "val/macro_f1"))
        self._append("val_accuracy", self._value(metrics, "val/accuracy"))
        self._append("val_top3", self._value(metrics, "val/top3"))
        self._append("val_crop_accuracy", self._value(metrics, "val/crop_accuracy"))
        optimizer = trainer.optimizers[0] if trainer.optimizers else None
        if optimizer is not None:
            self._append("learning_rate", float(optimizer.param_groups[0]["lr"]))

    @rank_zero_only
    def on_fit_end(self, trainer: pl.Trainer, pl_module: pl.LightningModule) -> None:
        """Write the training plots and log them to MLflow on rank zero."""
        try:
            paths = save_training_history(self.history, self.plots_dir)
        except Exception:
            LOGGER.exception("failed to write training plots")
            return
        self.artifacts.extend(paths)
        if self.run_id and self.tracking_uri:
            try:
                from mlflow.tracking import MlflowClient

                client = MlflowClient(tracking_uri=self.tracking_uri)
                for path in paths:
                    client.log_artifact(self.run_id, str(path), artifact_path="plots")
                client.set_tag(self.run_id, "git_commit", git_commit_id())
            except Exception:
                LOGGER.exception("failed to log training plots to MLflow")
        LOGGER.info("training plots written to %s", self.plots_dir)
