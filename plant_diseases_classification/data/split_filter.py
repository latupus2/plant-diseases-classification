"""Filter a frozen split down to the files that are present in a dataset."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, Optional

import pandas as pd

LOGGER = logging.getLogger(__name__)


def filter_split(
    split_file: str | Path,
    dataset_dir: str | Path,
    output_file: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Keep only split rows whose image exists in ``dataset_dir``.

    The original train/val/test assignment is preserved, so a subset of a
    near-duplicate-aware split remains near-duplicate-aware.
    """
    split_path = Path(split_file)
    dataset = Path(dataset_dir)
    if not split_path.is_file():
        raise FileNotFoundError(f"Split file is missing: {split_path}")
    if not dataset.is_dir():
        raise FileNotFoundError(f"Dataset directory is missing: {dataset}")

    frame = pd.read_csv(split_path, dtype=str)
    if "path" not in frame.columns:
        raise ValueError(f"Split file has no 'path' column: {split_path}")
    frame["path"] = frame["path"].str.replace("\\", "/", regex=False)

    available = {
        path.relative_to(dataset).as_posix()
        for path in dataset.rglob("*")
        if path.is_file()
    }
    filtered = frame[frame["path"].isin(available)].copy()
    if filtered.empty:
        raise ValueError(
            f"None of the {len(frame)} split rows exist in {dataset}; "
            "the archive and the split describe different datasets"
        )

    counts = filtered.groupby(["label", "split"]).size().unstack(fill_value=0)
    missing = {
        split: counts.index[counts.get(split, 0) == 0].tolist()
        for split in ("train", "val", "test")
        if split in counts.columns
    }

    target = Path(output_file) if output_file else split_path
    filtered.to_csv(target, index=False)
    result = {
        "rows": int(len(filtered)),
        "dropped": int(len(frame) - len(filtered)),
        "split_counts": {
            str(key): int(value) for key, value in filtered["split"].value_counts().items()
        },
        "missing": missing,
    }
    LOGGER.info(
        "filtered split: %s rows kept, %s dropped, counts=%s",
        result["rows"],
        result["dropped"],
        result["split_counts"],
    )
    for split, labels in missing.items():
        if labels:
            LOGGER.warning("%s split has no images for %s classes", split, len(labels))
    return result
