"""LightningDataModule for the frozen plant-disease split."""

from __future__ import annotations

from typing import Optional

import lightning as pl
from torch.utils.data import DataLoader

from plant_diseases_classification.data.labels import ClassSpace
from plant_diseases_classification.data.manifest import make_dataset, seed_worker


class PlantDiseaseDataModule(pl.LightningDataModule):
    """Build train/val/test loaders from the frozen manifest split."""

    def __init__(self, cfg, class_space: ClassSpace):
        super().__init__()
        self.cfg = cfg
        self.class_space = class_space
        self.train_dataset = None
        self.val_dataset = None
        self.test_dataset = None

    def setup(self, stage: Optional[str] = None) -> None:
        """Create only the datasets needed for the requested stage."""
        if stage in (None, "fit") and self.train_dataset is None:
            self.train_dataset = make_dataset(
                self.cfg, self.class_space, split="train", training=True
            )
        if stage in (None, "fit", "validate") and self.val_dataset is None:
            self.val_dataset = make_dataset(self.cfg, self.class_space, split="val", training=False)
        if stage in (None, "test") and self.test_dataset is None:
            self.test_dataset = make_dataset(
                self.cfg, self.class_space, split="test", training=False
            )

    def _loader(self, dataset, *, shuffle: bool) -> DataLoader:
        """Wrap a dataset in a loader configured from ``cfg.data``."""
        num_workers = int(self.cfg.data.num_workers)
        return DataLoader(
            dataset,
            batch_size=int(self.cfg.data.batch_size),
            shuffle=shuffle,
            num_workers=num_workers,
            pin_memory=bool(self.cfg.data.get("pin_memory", True)),
            drop_last=shuffle and len(dataset) >= int(self.cfg.data.batch_size),
            persistent_workers=num_workers > 0,
            worker_init_fn=seed_worker,
        )

    def train_dataloader(self) -> DataLoader:
        self.setup("fit")
        return self._loader(self.train_dataset, shuffle=True)

    def val_dataloader(self) -> DataLoader:
        self.setup("validate")
        return self._loader(self.val_dataset, shuffle=False)

    def test_dataloader(self) -> DataLoader:
        self.setup("test")
        return self._loader(self.test_dataset, shuffle=False)
