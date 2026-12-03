"""Canonical label space derived from merged_output4 and classes_v2."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping

EXCLUDED_DATASET_LABELS = {"Squash___powdery_mildew"}

DATASET_LABEL_RENAMES = {
    "Apple___rust": "apple___cedar_apple_rust",
    "Corn___rust": "corn___common_rust",
    "Rice___bacterial_blight": "rice___bacterial_leaf_blight",
    "Rice___blast": "rice___leaf_blast",
}

REQUIRED_CONDITION_FIELDS = (
    "label",
    "crop_id",
    "condition_id",
    "is_healthy",
    "name_en",
    "name_ru",
)


class LabelSpaceError(ValueError):
    """Raised when the dataset and serving label spaces disagree."""


def canonicalize_dataset_label(dataset_label: str) -> str:
    """Map a merged_output4 folder name to the serving label space."""
    if dataset_label in EXCLUDED_DATASET_LABELS:
        raise LabelSpaceError(f"label is excluded from the serving space: {dataset_label}")
    return DATASET_LABEL_RENAMES.get(dataset_label, dataset_label.lower())


@dataclass
class ClassSpace:
    version: str
    crops: List[Dict[str, Any]]
    conditions: List[Dict[str, Any]]
    label_to_index: Dict[str, int] = field(init=False)
    crop_index: Dict[str, int] = field(init=False)
    crop_to_indices: Dict[str, List[int]] = field(init=False)

    def __post_init__(self) -> None:
        self.label_to_index = {item["label"]: index for index, item in enumerate(self.conditions)}
        self.crop_index = {item["id"]: index for index, item in enumerate(self.crops)}
        self.crop_to_indices = {}
        for index, item in enumerate(self.conditions):
            self.crop_to_indices.setdefault(item["crop_id"], []).append(index)

    @property
    def labels(self) -> List[str]:
        return [item["label"] for item in self.conditions]

    @property
    def crop_ids(self) -> List[str]:
        return [item["id"] for item in self.crops]

    @property
    def num_conditions(self) -> int:
        return len(self.conditions)

    @property
    def num_crops(self) -> int:
        return len(self.crops)


def load_class_space(path: str | Path) -> ClassSpace:
    file_path = Path(path)
    if not file_path.is_file():
        raise FileNotFoundError(
            f"Class space not found: {file_path}. Run `pdc prepare-data` first."
        )
    with file_path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    validate_class_space(data, source=str(file_path))
    return ClassSpace(
        version=str(data["version"]),
        crops=list(data["crops"]),
        conditions=list(data["conditions"]),
    )


def validate_class_space(data: Mapping[str, Any], *, source: str = "classes") -> None:
    for key in ("version", "crops", "conditions"):
        if key not in data:
            raise LabelSpaceError(f"{source} is missing required key: {key}")
    crops = data["crops"]
    conditions = data["conditions"]
    if not isinstance(crops, list) or not crops:
        raise LabelSpaceError(f"{source} crops must be a non-empty list")
    if not isinstance(conditions, list) or not conditions:
        raise LabelSpaceError(f"{source} conditions must be a non-empty list")

    crop_ids = {item["id"] for item in crops}
    if len(crop_ids) != len(crops):
        raise LabelSpaceError(f"{source} contains duplicate crop ids")
    seen_labels = set()
    for item in conditions:
        for key in REQUIRED_CONDITION_FIELDS:
            if key not in item:
                raise LabelSpaceError(f"{source} condition is missing {key}: {item}")
        expected = f"{item['crop_id']}___{item['condition_id']}"
        if item["label"] != expected:
            raise LabelSpaceError(f"{source} label/id mismatch: {item['label']} != {expected}")
        if item["crop_id"] not in crop_ids:
            raise LabelSpaceError(f"{source} condition references unknown crop: {item}")
        if item["label"] in seen_labels:
            raise LabelSpaceError(f"{source} contains duplicate label: {item['label']}")
        seen_labels.add(item["label"])


def build_class_space(
    split_file: str | Path,
    classes_v2_file: str | Path,
    output_file: str | Path,
) -> ClassSpace:
    """Build the 137-class space and record the original dataset labels."""
    split_path = Path(split_file)
    classes_v2_path = Path(classes_v2_file)
    with classes_v2_path.open("r", encoding="utf-8") as handle:
        classes_v2 = json.load(handle)
    validate_class_space(classes_v2, source=str(classes_v2_path))

    dataset_labels = _read_dataset_labels(split_path)
    dataset_labels.discard(next(iter(EXCLUDED_DATASET_LABELS)))
    mapped: Dict[str, str] = {}
    for dataset_label in sorted(dataset_labels):
        canonical = canonicalize_dataset_label(dataset_label)
        if canonical in mapped:
            raise LabelSpaceError(
                f"Multiple dataset labels map to {canonical}: {mapped[canonical]}, {dataset_label}"
            )
        mapped[canonical] = dataset_label

    expected = {item["label"] for item in classes_v2["conditions"]}
    missing = expected - set(mapped)
    extra = set(mapped) - expected
    if missing or extra:
        raise LabelSpaceError(
            f"Label space mismatch. Missing: {sorted(missing)}. Extra: {sorted(extra)}"
        )

    conditions = []
    for item in classes_v2["conditions"]:
        entry = dict(item)
        entry["dataset_label"] = mapped[item["label"]]
        conditions.append(entry)

    result = {
        "version": str(classes_v2["version"]),
        "source_dataset": "merged_output4",
        "excluded_labels": sorted(EXCLUDED_DATASET_LABELS),
        "crops": list(classes_v2["crops"]),
        "conditions": conditions,
    }
    output_path = Path(output_file)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return load_class_space(output_path)


def _read_dataset_labels(split_file: Path) -> set[str]:
    if not split_file.is_file():
        raise FileNotFoundError(f"Split manifest not found: {split_file}")
    with split_file.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if "label" not in (reader.fieldnames or []):
            raise LabelSpaceError(f"{split_file} has no 'label' column")
        return {row["label"] for row in reader if row.get("label")}


def iter_dataset_labels(split_file: str | Path) -> Iterable[str]:
    with Path(split_file).open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            label = row.get("label")
            if label:
                yield label
