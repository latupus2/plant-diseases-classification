from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from plant_diseases_classification.data.archive import (
    DataArchiveError,
    extract_archive,
    find_dataset_root,
    guess_archive_name,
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
    assert guess_archive_name("https://drive.google.com/file/d/abc/view") == "merged_dataset.rar"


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
