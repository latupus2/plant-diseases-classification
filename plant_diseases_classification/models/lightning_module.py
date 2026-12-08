"""LightningModule with two classification heads and task metrics."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import lightning as pl
import torch
import torch.nn.functional as F
from torchmetrics import MetricCollection
from torchmetrics.classification import MulticlassAccuracy, MulticlassF1Score

from plant_diseases_classification.models.resnet50_twohead import ResNet50TwoHead


def _metric_collection(num_classes: int) -> MetricCollection:
    """Accuracy, macro-F1 and top-3 metrics for one classification head."""
    return MetricCollection(
        {
            "accuracy": MulticlassAccuracy(num_classes=num_classes, average="micro"),
            "macro_f1": MulticlassF1Score(num_classes=num_classes, average="macro"),
            "top3": MulticlassAccuracy(num_classes=num_classes, top_k=min(3, num_classes)),
        }
    )


class PlantDiseaseModule(pl.LightningModule):
    """LightningModule that trains both heads with a weighted cross-entropy loss.

    The crop and condition losses are combined using ``crop_weight`` and
    ``condition_weight``; ``label_smoothing`` is shared, and the optimizer is
    AdamW with a cosine schedule over ``max_epochs``.
    """

    def __init__(
        self,
        *,
        num_crops: int,
        num_conditions: int,
        image_size: int,
        dropout_crop: float,
        dropout_condition: float,
        gem_p: float,
        learning_rate: float,
        weight_decay: float,
        betas: tuple[float, float],
        crop_weight: float,
        condition_weight: float,
        label_smoothing: float,
        max_epochs: int,
    ):
        super().__init__()
        self.model = ResNet50TwoHead(
            num_crops=num_crops,
            num_conditions=num_conditions,
            image_size=image_size,
            dropout_crop=dropout_crop,
            dropout_condition=dropout_condition,
            gem_p=gem_p,
        )
        self.num_crops = num_crops
        self.num_conditions = num_conditions
        self.learning_rate = learning_rate
        self.weight_decay = weight_decay
        self.betas = betas
        self.crop_weight = crop_weight
        self.condition_weight = condition_weight
        self.label_smoothing = label_smoothing
        self.max_epochs = max_epochs
        self.train_metrics = _metric_collection(num_conditions)
        self.val_metrics = _metric_collection(num_conditions)
        self.test_metrics = _metric_collection(num_conditions)
        self.train_crop_metrics = _metric_collection(num_crops)
        self.val_crop_metrics = _metric_collection(num_crops)
        self.test_crop_metrics = _metric_collection(num_crops)
        self._val_predictions: List[torch.Tensor] = []
        self._val_targets: List[torch.Tensor] = []
        self._test_predictions: List[torch.Tensor] = []
        self._test_targets: List[torch.Tensor] = []
        self.last_val_predictions: Optional[torch.Tensor] = None
        self.last_val_targets: Optional[torch.Tensor] = None
        self.last_test_predictions: Optional[torch.Tensor] = None
        self.last_test_targets: Optional[torch.Tensor] = None

    def forward(self, inputs: torch.Tensor):
        return self.model(inputs)

    def _shared_step(self, batch: Dict[str, Any], stage: str):
        """Compute the weighted loss, log it and update the stage metrics."""
        images = batch["image"]
        crop_targets = batch["crop_target"]
        condition_targets = batch["condition_target"]
        crop_logits, condition_logits, _features = self(images)
        crop_loss = F.cross_entropy(crop_logits, crop_targets, label_smoothing=self.label_smoothing)
        condition_loss = F.cross_entropy(
            condition_logits, condition_targets, label_smoothing=self.label_smoothing
        )
        loss = self.crop_weight * crop_loss + self.condition_weight * condition_loss

        self.log(f"{stage}/loss", loss, prog_bar=True, on_step=False, on_epoch=True)
        self.log(f"{stage}/crop_loss", crop_loss, on_step=False, on_epoch=True)
        self.log(f"{stage}/condition_loss", condition_loss, on_step=False, on_epoch=True)

        metrics = getattr(self, f"{stage}_metrics")
        crop_metrics = getattr(self, f"{stage}_crop_metrics")
        metrics.update(condition_logits.softmax(dim=-1), condition_targets)
        crop_metrics.update(crop_logits.softmax(dim=-1), crop_targets)
        return loss, crop_logits, condition_logits, crop_targets, condition_targets

    def training_step(self, batch: Dict[str, Any], batch_idx: int):
        loss, _crop_logits, _condition_logits, _crop_targets, _condition_targets = (
            self._shared_step(batch, "train")
        )
        return loss

    def validation_step(self, batch: Dict[str, Any], batch_idx: int):
        loss, crop_logits, condition_logits, crop_targets, condition_targets = self._shared_step(
            batch, "val"
        )
        self._val_predictions.append(condition_logits.argmax(dim=-1).detach().cpu())
        self._val_targets.append(condition_targets.detach().cpu())
        return loss

    def test_step(self, batch: Dict[str, Any], batch_idx: int):
        loss, crop_logits, condition_logits, crop_targets, condition_targets = self._shared_step(
            batch, "test"
        )
        self._test_predictions.append(condition_logits.argmax(dim=-1).detach().cpu())
        self._test_targets.append(condition_targets.detach().cpu())
        return loss

    def on_train_epoch_end(self) -> None:
        self._log_metrics("train")
        self.train_metrics.reset()
        self.train_crop_metrics.reset()

    def on_validation_epoch_end(self) -> None:
        self._log_metrics("val")
        self.val_metrics.reset()
        self.val_crop_metrics.reset()
        if self._val_predictions:
            self.last_val_predictions = torch.cat(self._val_predictions)
            self.last_val_targets = torch.cat(self._val_targets)
        self._val_predictions = []
        self._val_targets = []

    def on_test_epoch_end(self) -> None:
        self._log_metrics("test")
        self.test_metrics.reset()
        self.test_crop_metrics.reset()
        if self._test_predictions:
            self.last_test_predictions = torch.cat(self._test_predictions)
            self.last_test_targets = torch.cat(self._test_targets)
        self._test_predictions = []
        self._test_targets = []

    def _log_metrics(self, stage: str) -> None:
        """Log computed metrics for ``stage`` and its crop head."""
        metrics = getattr(self, f"{stage}_metrics").compute()
        crop_metrics = getattr(self, f"{stage}_crop_metrics").compute()
        for name, value in metrics.items():
            self.log(f"{stage}/{name}", value, prog_bar=(stage != "train"))
        for name, value in crop_metrics.items():
            self.log(f"{stage}/crop_{name}", value, prog_bar=False)

    def configure_optimizers(self):
        """Use AdamW with a cosine learning-rate schedule per epoch."""
        optimizer = torch.optim.AdamW(
            self.parameters(),
            lr=self.learning_rate,
            weight_decay=self.weight_decay,
            betas=self.betas,
        )
        scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
            optimizer,
            T_max=max(1, self.max_epochs),
            eta_min=self.learning_rate * 0.01,
        )
        return {
            "optimizer": optimizer,
            "lr_scheduler": {"scheduler": scheduler, "interval": "epoch"},
        }
