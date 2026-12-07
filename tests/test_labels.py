"""Tests for the dataset-derived label space."""

from __future__ import annotations

from pathlib import Path

import pytest

from plant_diseases_classification.data.labels import (
    LabelSpaceError,
    build_class_space,
    validate_class_space,
)


def test_build_class_space_uses_dataset_directory_names(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    for name in ("Apple___rust", "Apple___scab", "Tomato___healthy"):
        (raw_dir / name).mkdir(parents=True)
    output_file = tmp_path / "classes.json"

    space = build_class_space(raw_dir, output_file, version="test")

    assert output_file.is_file()
    assert space.version == "test"
    assert space.num_crops == 2
    assert space.num_conditions == 3
    assert space.labels == ["apple___rust", "apple___scab", "tomato___healthy"]
    assert space.conditions[0]["crop_id"] == "apple"
    assert space.conditions[0]["condition_id"] == "rust"
    assert space.conditions[0]["is_healthy"] is False
    assert space.conditions[0]["name_en"] == "Rust"
    assert space.conditions[2]["is_healthy"] is True


def test_build_class_space_rejects_names_without_separator(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    (raw_dir / "Apple").mkdir(parents=True)
    with pytest.raises(LabelSpaceError):
        build_class_space(raw_dir, tmp_path / "classes.json", version="test")


def test_validate_rejects_label_id_mismatch() -> None:
    data = {
        "version": "test",
        "crops": [{"id": "apple", "name_en": "Apple", "name_ru": "Apple"}],
        "conditions": [
            {
                "label": "apple___scab",
                "crop_id": "apple",
                "condition_id": "black_rot",
                "is_healthy": False,
                "name_en": "Scab",
                "name_ru": "Scab",
            }
        ],
    }
    with pytest.raises(LabelSpaceError):
        validate_class_space(data)
