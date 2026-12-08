"""Manifest preparation and PyTorch datasets."""

from __future__ import annotations

import hashlib
import json
import logging
import random
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

import numpy as np
import pandas as pd
import torch
from PIL import Image
from torch.utils.data import Dataset

from plant_diseases_classification.data.labels import (
    ClassSpace,
    build_class_space,
    load_class_space,
)
from plant_diseases_classification.data.transforms import (
    build_eval_transform,
    build_train_transform,
)

LOGGER = logging.getLogger(__name__)
MANIFEST_COLUMNS = ["path", "label", "split", "crop_id", "condition_id"]


def prepare_dataset(cfg) -> Dict[str, Any]:
    """Build classes.json, manifest.csv and stats.json from the frozen split."""
    raw_dir = Path(cfg.data.raw_dataset)
    split_file = Path(cfg.data.split_file)
    classes_file = Path(cfg.data.classes_file)
    manifest_file = Path(cfg.data.manifest_file)
    stats_file = Path(cfg.data.stats_file)

    if not raw_dir.is_dir():
        raise FileNotFoundError(f"Raw dataset is missing: {raw_dir}")
    if not split_file.is_file():
        raise FileNotFoundError(f"Frozen split file is missing: {split_file}")

    class_space = build_class_space(
        raw_dir,
        classes_file,
        version=str(cfg.data.classes_version),
    )
    manifest = build_manifest(split_file, raw_dir, class_space, manifest_file)
    stats = _build_stats(manifest, split_file, stats_file)
    LOGGER.info(
        "prepared %s rows, %s classes, %s crops",
        len(manifest),
        class_space.num_conditions,
        class_space.num_crops,
    )
    return {"class_space": class_space, "manifest": manifest, "stats": stats}


def build_manifest(
    split_file: Path,
    raw_dir: Path,
    class_space: ClassSpace,
    output_file: Path,
) -> pd.DataFrame:
    """Convert the frozen split CSV into the canonical manifest columns.

    Keeps only train/val/test rows, resolves crop and condition ids from the
    class space, and fails if any listed image is missing on disk.
    """
    frame = pd.read_csv(split_file, dtype=str)
    required = {"path", "label", "split"}
    missing_columns = required - set(frame.columns)
    if missing_columns:
        raise ValueError(f"Split file is missing columns: {sorted(missing_columns)}")

    frame = frame[frame["split"].isin(["train", "val", "test"])].copy()
    frame["label"] = frame["label"].str.strip().str.lower()

    unknown = sorted(set(frame["label"]) - set(class_space.label_to_index))
    if unknown:
        raise ValueError(f"Labels are absent from classes.json: {unknown}")

    metadata = {item["label"]: item for item in class_space.conditions}
    frame["crop_id"] = [metadata[value]["crop_id"] for value in frame["label"]]
    frame["condition_id"] = [metadata[value]["condition_id"] for value in frame["label"]]
    frame["path"] = frame["path"].str.replace("\\", "/", regex=False)

    missing_files = []
    for relative_path in frame["path"]:
        if not (raw_dir / relative_path).is_file():
            missing_files.append(relative_path)
            if len(missing_files) >= 10:
                break
    if missing_files:
        raise FileNotFoundError(f"Dataset files are missing, first entries: {missing_files}")

    output = frame[MANIFEST_COLUMNS].sort_values(["split", "label", "path"]).reset_index(drop=True)
    output_file.parent.mkdir(parents=True, exist_ok=True)
    output.to_csv(output_file, index=False)
    return output


def _build_stats(manifest: pd.DataFrame, split_file: Path, output_file: Path) -> Dict[str, Any]:
    split_hash = hashlib.sha256(split_file.read_bytes()).hexdigest()
    split_counts = manifest["split"].value_counts().sort_index().to_dict()
    label_counts = manifest.groupby(["label", "split"]).size().unstack(fill_value=0)
    stats = {
        "rows": int(len(manifest)),
        "classes": int(manifest["label"].nunique()),
        "crops": int(manifest["crop_id"].nunique()),
        "split_counts": {str(key): int(value) for key, value in split_counts.items()},
        "split_sha256": split_hash,
        "class_counts": {
            str(label): {str(split): int(value) for split, value in row.items()}
            for label, row in label_counts.iterrows()
        },
    }
    output_file.parent.mkdir(parents=True, exist_ok=True)
    with output_file.open("w", encoding="utf-8") as handle:
        json.dump(stats, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return stats


def load_manifest(path: Path, split: str) -> pd.DataFrame:
    """Read the manifest and return only the rows for ``split``."""
    frame = pd.read_csv(path, dtype=str)
    return frame[frame["split"] == split].reset_index(drop=True)


class PlantDiseaseDataset(Dataset):
    """Manifest-backed dataset returning images with crop/condition targets.

    ``max_images_per_class`` optionally subsamples each label deterministically
    using ``seed``; this is what the fast configurations rely on.
    """

    def __init__(
        self,
        manifest_file: Path,
        raw_dir: Path,
        class_space: ClassSpace,
        *,
        split: str,
        transform,
        max_images_per_class: Optional[int] = None,
        seed: int = 42,
    ):
        frame = load_manifest(manifest_file, split)
        if max_images_per_class is not None and len(frame) > 0:
            frame = (
                frame.sample(frac=1.0, random_state=seed)
                .groupby("label", group_keys=False)
                .head(int(max_images_per_class))
                .sort_values("path")
                .reset_index(drop=True)
            )
        self.frame = frame
        self.raw_dir = Path(raw_dir)
        self.transform = transform
        self.label_to_index = class_space.label_to_index
        self.crop_index = class_space.crop_index

    def __len__(self) -> int:
        return len(self.frame)

    def __getitem__(self, index: int) -> Dict[str, Any]:
        """Load one image, retrying a few random rows if it is unreadable."""
        last_error: Optional[Exception] = None
        attempts = min(3, len(self.frame))
        for attempt in range(attempts):
            row_index = index if attempt == 0 else random.randrange(len(self.frame))
            row = self.frame.iloc[row_index]
            image_path = self.raw_dir / str(row["path"])
            try:
                with Image.open(image_path) as image:
                    image.load()
                    array = self.transform(image.convert("RGB"))
            except (OSError, ValueError, TypeError) as exc:
                last_error = exc
                LOGGER.warning("skipping unreadable image %s: %s", image_path, exc)
                continue
            return {
                "image": torch.from_numpy(array),
                "crop_target": torch.tensor(self.crop_index[str(row["crop_id"])], dtype=torch.long),
                "condition_target": torch.tensor(
                    self.label_to_index[str(row["label"])], dtype=torch.long
                ),
                "path": str(row["path"]),
            }
        raise RuntimeError(
            f"could not read a training image at index {index}: {last_error}"
        ) from last_error


def seed_worker(worker_id: int) -> None:
    """Seed Python and NumPy RNGs so DataLoader workers are reproducible."""
    worker_seed = torch.initial_seed() % (2**32)
    np.random.seed(worker_seed)
    random.seed(worker_seed)


def make_dataset(
    cfg,
    class_space: ClassSpace,
    *,
    split: str,
    training: bool,
) -> PlantDiseaseDataset:
    """Build a dataset for ``split`` with the matching train/eval transform."""
    manifest_file = Path(cfg.data.manifest_file)
    if not manifest_file.is_file():
        raise FileNotFoundError(
            f"Manifest not found: {manifest_file}. Run `pdc prepare-data` first."
        )
    transform = build_train_transform(cfg.data) if training else build_eval_transform(cfg.data)
    if training:
        limit = cfg.data.get("max_images_per_class")
    elif split == "val":
        limit = cfg.data.get("max_eval_images_per_class")
    else:
        limit = None
    return PlantDiseaseDataset(
        manifest_file=manifest_file,
        raw_dir=Path(cfg.data.raw_dataset),
        class_space=class_space,
        split=split,
        transform=transform,
        max_images_per_class=limit,
        seed=int(cfg.data.seed),
    )


def load_class_space_from_config(cfg) -> ClassSpace:
    """Load the class space referenced by ``cfg.data.classes_file``."""
    return load_class_space(cfg.data.classes_file)


def manifest_summary(manifest_file: Path) -> Mapping[str, Any]:
    """Return row, label and per-split counts for a manifest file."""
    frame = pd.read_csv(manifest_file, dtype=str)
    return {
        "rows": int(len(frame)),
        "labels": int(frame["label"].nunique()),
        "splits": {str(key): int(value) for key, value in frame["split"].value_counts().items()},
    }


__all__ = [
    "PlantDiseaseDataset",
    "build_manifest",
    "load_class_space_from_config",
    "load_manifest",
    "make_dataset",
    "manifest_summary",
    "prepare_dataset",
    "seed_worker",
]
