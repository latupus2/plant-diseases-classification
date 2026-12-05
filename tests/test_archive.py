from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from omegaconf import OmegaConf

from plant_diseases_classification.data.archive import (
    DataArchiveError,
    extract_archive,
    find_dataset_root,
    guess_archive_name,
    hydrate_dataset,
    resolve_archive_url,
    validate_dataset,
)


def _write_zip(path: Path, entries: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for name, payload in entries.items():
            archive.writestr(name, payload)
    return path


def test_resolve_google_drive_share_link() -> None:
    url = "https://drive.google.com/file/d/10VK4kEN-LEQrWUYx0wrJRgOAtUtl7nC7/view?usp=sharing"
    resolved = resolve_archive_url(url)
    assert resolved.startswith("https://drive.usercontent.google.com/download?")
    assert "id=10VK4kEN-LEQrWUYx0wrJRgOAtUtl7nC7" in resolved
    assert "confirm=t" in resolved


def test_resolve_direct_download_link_is_unchanged() -> None:
    url = "https://drive.usercontent.google.com/download?id=abc123&export=download"
    assert resolve_archive_url(url) == url


def test_resolve_plain_https_link_is_unchanged() -> None:
    url = "https://example.com/data/merged_dataset.zip"
    assert resolve_archive_url(url) == url


def test_resolve_rejects_unrecognised_drive_link() -> None:
    with pytest.raises(DataArchiveError):
        resolve_archive_url("https://drive.google.com/drive/folders/abc")


def test_guess_archive_name() -> None:
    assert guess_archive_name("https://example.com/data/raw.tar.zst") == "raw.tar.zst"
    assert guess_archive_name("https://drive.google.com/file/d/abc/view") == "merged_dataset.zip"


def test_extract_zip_and_validate(tmp_path: Path) -> None:
    archive = _write_zip(
        tmp_path / "dataset.zip",
        {
            "merged_dataset/Apple___healthy/a.jpg": b"a",
            "merged_dataset/Apple___healthy/b.jpg": b"b",
            "merged_dataset/Apple___scab/c.jpg": b"c",
        },
    )
    destination = tmp_path / "extracted"
    extract_archive(archive, destination)

    root = find_dataset_root(destination)
    counts = validate_dataset(root, min_classes=2)
    assert root.name == "merged_dataset"
    assert counts == {"classes": 2, "images": 3}


def test_find_dataset_root_accepts_a_single_directory(tmp_path: Path) -> None:
    (tmp_path / "renamed").mkdir()
    assert find_dataset_root(tmp_path).name == "renamed"


def test_find_dataset_root_rejects_ambiguous_layout(tmp_path: Path) -> None:
    (tmp_path / "one").mkdir()
    (tmp_path / "two").mkdir()
    with pytest.raises(DataArchiveError):
        find_dataset_root(tmp_path)


def test_find_dataset_root_accepts_classes_at_archive_root(tmp_path: Path) -> None:
    for name in ("Apple___healthy", "Apple___scab", "Apple___rust"):
        (tmp_path / name).mkdir()
    assert find_dataset_root(tmp_path, min_classes=3) == tmp_path


def test_validate_rejects_class_without_images(tmp_path: Path) -> None:
    root = tmp_path / "merged_dataset"
    (root / "Apple___healthy").mkdir(parents=True)
    (root / "Apple___scab").mkdir()
    (root / "Apple___scab" / "leaf.jpg").write_bytes(b"x")
    with pytest.raises(DataArchiveError):
        validate_dataset(root, min_classes=2)


def _write_dataset_archive(tmp_path: Path, *, root_classes: bool = False) -> Path:
    prefix = "" if root_classes else "merged_dataset/"
    return _write_zip(
        tmp_path / "dataset.zip",
        {
            f"{prefix}Apple___healthy/a.jpg": b"a",
            f"{prefix}Apple___scab/b.jpg": b"b",
            "splits/split.csv": (
                "path,label,split\n"
                "Apple___healthy/a.jpg,apple___healthy,train\n"
                "Apple___scab/b.jpg,apple___scab,test\n"
            ).encode(),
            "splits/params.json": b"{}",
            "splits/report.md": b"# report\n",
        },
    )


def _hydrate_config(tmp_path: Path) -> OmegaConf:
    return OmegaConf.create(
        {
            "data": {
                "raw_dataset": str(tmp_path / "data" / "raw" / "merged_dataset"),
                "split_file": str(tmp_path / "data" / "splits" / "split.csv"),
            },
            "paths": {
                "project_root": str(tmp_path),
                "artifacts_dir": str(tmp_path / "artifacts"),
            },
            "min_classes": 2,
        }
    )


def test_hydrate_dataset_installs_splits(tmp_path: Path, monkeypatch) -> None:
    archive = _write_dataset_archive(tmp_path)
    cfg = _hydrate_config(tmp_path)
    monkeypatch.setattr(
        "plant_diseases_classification.data.archive._add_to_dvc",
        lambda *args, **kwargs: False,
    )

    result = hydrate_dataset(cfg, archive=str(archive))

    splits_dir = tmp_path / "data" / "splits"
    assert result["splits"] == str(splits_dir)
    assert (splits_dir / "split.csv").is_file()
    assert (splits_dir / "params.json").is_file()
    assert (splits_dir / "report.md").is_file()
    assert (tmp_path / "data" / "raw" / "merged_dataset" / "Apple___healthy" / "a.jpg").is_file()


def test_hydrate_dataset_rejects_splits_at_archive_root(tmp_path: Path) -> None:
    archive = _write_dataset_archive(tmp_path, root_classes=True)
    cfg = _hydrate_config(tmp_path)

    with pytest.raises(DataArchiveError, match="merged_dataset"):
        hydrate_dataset(cfg, archive=str(archive))


def test_hydrate_dataset_installs_splits_without_replacing_images(
    tmp_path: Path, monkeypatch
) -> None:
    raw_root = tmp_path / "data" / "raw" / "merged_dataset"
    (raw_root / "Apple___healthy").mkdir(parents=True)
    (raw_root / "Apple___healthy" / "existing.jpg").write_bytes(b"keep")
    (raw_root / "Apple___scab").mkdir()
    (raw_root / "Apple___scab" / "existing.jpg").write_bytes(b"keep")

    archive = _write_dataset_archive(tmp_path)
    cfg = _hydrate_config(tmp_path)
    monkeypatch.setattr(
        "plant_diseases_classification.data.archive._add_to_dvc",
        lambda *args, **kwargs: False,
    )

    result = hydrate_dataset(cfg, archive=str(archive))

    assert result["splits"] == str(tmp_path / "data" / "splits")
    assert (tmp_path / "data" / "splits" / "split.csv").is_file()
    # The already-present image tree must not be replaced or backed up.
    assert (raw_root / "Apple___healthy" / "existing.jpg").read_bytes() == b"keep"
    assert not (raw_root / "Apple___healthy" / "a.jpg").exists()
    assert result["backup"] is None
