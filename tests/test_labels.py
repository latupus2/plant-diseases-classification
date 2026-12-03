"""Tests for the frozen label space and dataset-label mapping."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from plant_diseases_classification.data.labels import (
    DATASET_LABEL_RENAMES,
    EXCLUDED_DATASET_LABELS,
    LabelSpaceError,
    build_class_space,
    canonicalize_dataset_label,
    load_class_space,
    validate_class_space,
)
from plant_diseases_classification.paths import PROJECT_ROOT

CLASSES_V2 = PROJECT_ROOT / "data" / "classes" / "classes_v2.json"


def test_serving_class_space_has_137_conditions() -> None:
    space = load_class_space(CLASSES_V2)
    assert space.version == "2026.2"
    assert space.num_crops == 26
    assert space.num_conditions == 137
    assert len(space.labels) == len(set(space.labels))
    assert sum(len(indices) for indices in space.crop_to_indices.values()) == 137


def test_dataset_renames_are_the_expected_four() -> None:
    assert DATASET_LABEL_RENAMES == {
        "Apple___rust": "apple___cedar_apple_rust",
        "Corn___rust": "corn___common_rust",
        "Rice___bacterial_blight": "rice___bacterial_leaf_blight",
        "Rice___blast": "rice___leaf_blast",
    }
    assert canonicalize_dataset_label("Tomato___Late_blight") == "tomato___late_blight"
    assert canonicalize_dataset_label("Corn___rust") == "corn___common_rust"


def test_squash_is_excluded() -> None:
    with pytest.raises(LabelSpaceError):
        canonicalize_dataset_label(next(iter(EXCLUDED_DATASET_LABELS)))


def test_build_class_space_maps_original_dataset_labels(tmp_path: Path) -> None:
    split_file = tmp_path / "split.csv"
    split_file.write_text(
        "path,label,split\n"
        "apple/one.png,Apple___rust,train\n"
        "apple/two.png,Apple___scab,val\n"
        "tomato/three.png,Tomato___healthy,test\n"
        "squash/four.png,Squash___powdery_mildew,train\n",
        encoding="utf-8",
    )
    classes_v2 = {
        "version": "test",
        "crops": [
            {"id": "apple", "name_en": "Apple", "name_ru": "Apple"},
            {"id": "tomato", "name_en": "Tomato", "name_ru": "Tomato"},
        ],
        "conditions": [
            {
                "label": "apple___cedar_apple_rust",
                "crop_id": "apple",
                "condition_id": "cedar_apple_rust",
                "is_healthy": False,
                "name_en": "Cedar apple rust",
                "name_ru": "Cedar apple rust",
            },
            {
                "label": "apple___scab",
                "crop_id": "apple",
                "condition_id": "scab",
                "is_healthy": False,
                "name_en": "Scab",
                "name_ru": "Scab",
            },
            {
                "label": "tomato___healthy",
                "crop_id": "tomato",
                "condition_id": "healthy",
                "is_healthy": True,
                "name_en": "Healthy",
                "name_ru": "Healthy",
            },
        ],
    }
    classes_v2_file = tmp_path / "classes_v2.json"
    classes_v2_file.write_text(json.dumps(classes_v2), encoding="utf-8")
    output_file = tmp_path / "classes.json"

    space = build_class_space(split_file, classes_v2_file, output_file)

    assert output_file.is_file()
    assert space.num_conditions == 3
    assert space.conditions[0]["dataset_label"] == "Apple___rust"
    assert space.conditions[2]["dataset_label"] == "Tomato___healthy"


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
