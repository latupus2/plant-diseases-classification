from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from omegaconf import OmegaConf

from plant_diseases_classification.data.download import (
    DataUnavailableError,
    ensure_dataset,
)


def _write_zip(path: Path, entries: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for name, payload in entries.items():
            archive.writestr(name, payload)
    return path


def _config(tmp_path: Path, *, archive: Path | None = None) -> OmegaConf:
    return OmegaConf.create(
        {
            "data": {
                "raw_dataset": str(tmp_path / "data" / "raw" / "merged_dataset"),
                "split_file": str(tmp_path / "data" / "splits" / "split.csv"),
                "archive_path": str(archive) if archive else "",
                "archive_url": "",
            },
            "paths": {
                "project_root": str(tmp_path),
                "artifacts_dir": str(tmp_path / "artifacts"),
            },
            "min_classes": 2,
        }
    )


def _make_dataset(root: Path, *, count: int = 100) -> None:
    for index in range(count):
        class_dir = root / f"Apple___class_{index:03d}"
        class_dir.mkdir(parents=True)
        (class_dir / "leaf.jpg").write_bytes(b"x")


def _make_archive(tmp_path: Path) -> Path:
    return _write_zip(
        tmp_path / "dataset.zip",
        {
            "merged_dataset/Apple___healthy/new.jpg": b"new",
            "merged_dataset/Apple___scab/new.jpg": b"new",
            "splits/split.csv": (
                "path,label,split\n"
                "Apple___healthy/new.jpg,apple___healthy,train\n"
                "Apple___scab/new.jpg,apple___scab,test\n"
            ).encode(),
            "splits/params.json": b"{}",
        },
    )


def test_ensure_dataset_reports_a_missing_dataset(tmp_path: Path) -> None:
    with pytest.raises(DataUnavailableError, match="raw dataset"):
        ensure_dataset(_config(tmp_path), require_split=True)


def test_ensure_dataset_installs_the_split_without_replacing_images(
    tmp_path: Path, monkeypatch
) -> None:
    raw_root = tmp_path / "data" / "raw" / "merged_dataset"
    _make_dataset(raw_root)
    archive = _make_archive(tmp_path)
    cfg = _config(tmp_path, archive=archive)
    monkeypatch.setattr(
        "plant_diseases_classification.data.archive._add_to_dvc",
        lambda *args, **kwargs: False,
    )

    result = ensure_dataset(cfg, require_split=True)

    assert result == raw_root
    assert (tmp_path / "data" / "splits" / "split.csv").is_file()
    assert (raw_root / "Apple___class_000" / "leaf.jpg").is_file()
    assert not (raw_root / "Apple___healthy").exists()


def test_ensure_dataset_accepts_an_existing_split_without_an_archive(tmp_path: Path) -> None:
    raw_root = tmp_path / "data" / "raw" / "merged_dataset"
    _make_dataset(raw_root)
    split_file = tmp_path / "data" / "splits" / "split.csv"
    split_file.parent.mkdir(parents=True)
    split_file.write_bytes(b"path,label,split\n")

    assert ensure_dataset(_config(tmp_path), require_split=True) == raw_root
