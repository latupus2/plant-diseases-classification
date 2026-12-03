"""End-to-end tests for the manifest builder on a tiny synthetic dataset."""

from __future__ import annotations

import json
from pathlib import Path

from omegaconf import OmegaConf
from PIL import Image

from plant_diseases_classification.data.manifest import (
    PlantDiseaseDataset,
    build_manifest,
    prepare_dataset,
)


def make_config(tmp_path: Path) -> OmegaConf:
    data_dir = tmp_path / "data"
    raw_dir = data_dir / "raw" / "merged_dataset"
    splits_dir = data_dir / "splits"
    classes_dir = data_dir / "classes"
    for directory in (raw_dir, splits_dir, classes_dir):
        directory.mkdir(parents=True, exist_ok=True)
    for relative in ("apple/one.png", "apple/two.png", "tomato/three.png"):
        path = raw_dir / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (32, 32), (10, 20, 30)).save(path)
    split_file = splits_dir / "split.csv"
    split_file.write_text(
        "path,label,split\n"
        "apple/one.png,Apple___healthy,train\n"
        "apple/two.png,Apple___scab,train\n"
        "tomato/three.png,Tomato___healthy,val\n"
        "squash/four.png,Squash___powdery_mildew,test\n",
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
                "label": "apple___healthy",
                "crop_id": "apple",
                "condition_id": "healthy",
                "is_healthy": True,
                "name_en": "Healthy",
                "name_ru": "Healthy",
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
    classes_v2_file = classes_dir / "classes_v2.json"
    classes_v2_file.write_text(json.dumps(classes_v2), encoding="utf-8")
    return OmegaConf.create(
        {
            "paths": {"project_root": str(tmp_path), "plots_dir": str(tmp_path / "plots")},
            "data": {
                "raw_dataset": str(raw_dir),
                "split_file": str(split_file),
                "classes_v2_file": str(classes_v2_file),
                "classes_file": str(classes_dir / "classes.json"),
                "manifest_file": str(splits_dir / "manifest.csv"),
                "stats_file": str(splits_dir / "stats.json"),
                "max_images_per_class": 1,
                "max_eval_images_per_class": 1,
                "seed": 42,
                "image_size": 64,
                "mean": [0.485, 0.456, 0.406],
                "std": [0.229, 0.224, 0.225],
                "augmentation": {
                    "random_resized_crop_scale": [0.7, 1.0],
                    "random_resized_crop_ratio": [0.75, 1.3333333333],
                    "horizontal_flip_probability": 0.5,
                    "rotation_degrees": 15.0,
                    "brightness": 0.15,
                    "contrast": 0.15,
                    "saturation": 0.15,
                },
            },
        }
    )


def test_prepare_dataset_writes_manifest_and_stats(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    result = prepare_dataset(config)
    rows = result["manifest"]
    assert len(rows) == 3
    assert set(rows["label"]) == {"apple___healthy", "apple___scab", "tomato___healthy"}
    manifest_file = Path(config.data.manifest_file)
    assert manifest_file.is_file()
    stats = json.loads(Path(config.data.stats_file).read_text(encoding="utf-8"))
    assert stats["rows"] == 3
    assert stats["classes"] == 3


def test_manifest_builder_rejects_missing_files(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    (Path(config.data.raw_dataset) / "apple" / "one.png").unlink()
    try:
        prepare_dataset(config)
    except FileNotFoundError as error:
        assert "apple/one.png" in str(error)
    else:
        raise AssertionError("prepare_dataset should reject a missing image")


def test_dataset_subsamples_deterministically(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    result = prepare_dataset(config)
    dataset = PlantDiseaseDataset(
        Path(config.data.manifest_file),
        Path(config.data.raw_dataset),
        result["class_space"],
        split="train",
        transform=lambda image: __import__("numpy").zeros((3, 64, 64), dtype="float32"),
        max_images_per_class=1,
        seed=42,
    )
    assert len(dataset) == 2
    first = dataset[0]
    assert first["image"].shape == (3, 64, 64)
    assert int(first["crop_target"]) in (0, 1)


def test_build_manifest_columns_are_stable(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    result = prepare_dataset(config)
    manifest = build_manifest(
        Path(config.data.split_file),
        Path(config.data.raw_dataset),
        result["class_space"],
        tmp_path / "copy.csv",
    )
    assert list(manifest.columns) == [
        "path",
        "dataset_label",
        "label",
        "split",
        "crop_id",
        "condition_id",
    ]
