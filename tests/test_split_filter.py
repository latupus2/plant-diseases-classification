from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from plant_diseases_classification.data.split_filter import filter_split


def _write_split(path: Path) -> Path:
    frame = pd.DataFrame(
        [
            {"path": "Apple___healthy/a.jpg", "label": "apple___healthy", "split": "train"},
            {"path": "Apple___healthy/b.jpg", "label": "apple___healthy", "split": "val"},
            {"path": "Apple___healthy/c.jpg", "label": "apple___healthy", "split": "test"},
            {"path": "Apple___scab/d.jpg", "label": "apple___scab", "split": "train"},
            {"path": "Apple___scab/e.jpg", "label": "apple___scab", "split": "val"},
            {"path": "Apple___scab/missing.jpg", "label": "apple___scab", "split": "test"},
        ]
    )
    frame.to_csv(path, index=False)
    return path


def test_filter_split_keeps_only_existing_images(tmp_path: Path) -> None:
    dataset = tmp_path / "merged_dataset"
    (dataset / "Apple___healthy").mkdir(parents=True)
    (dataset / "Apple___scab").mkdir()
    for name in ("a.jpg", "b.jpg", "c.jpg"):
        (dataset / "Apple___healthy" / name).write_bytes(b"x")
    for name in ("d.jpg", "e.jpg"):
        (dataset / "Apple___scab" / name).write_bytes(b"x")

    split_file = _write_split(tmp_path / "split.csv")
    result = filter_split(split_file, dataset, tmp_path / "filtered.csv")

    filtered = pd.read_csv(tmp_path / "filtered.csv")
    assert result["rows"] == 5
    assert result["dropped"] == 1
    assert len(filtered) == 5
    assert "Apple___scab/missing.jpg" not in set(filtered["path"])
    assert result["split_counts"] == {"train": 2, "val": 2, "test": 1}


def test_filter_split_rejects_a_completely_different_dataset(tmp_path: Path) -> None:
    dataset = tmp_path / "merged_dataset"
    (dataset / "Other___class").mkdir(parents=True)
    (dataset / "Other___class" / "x.jpg").write_bytes(b"x")
    split_file = _write_split(tmp_path / "split.csv")
    with pytest.raises(ValueError):
        filter_split(split_file, dataset, tmp_path / "filtered.csv")
