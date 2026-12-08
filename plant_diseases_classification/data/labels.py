"""Dataset-derived label space for training and serving."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping

LABEL_SEPARATOR = "___"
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


def dataset_label_to_label(dataset_label: str) -> str:
    """Convert a dataset folder name to the lower-case serving label."""
    return dataset_label.strip().lower()


def _display_name(identifier: str) -> str:
    return identifier.replace("_", " ").title()


@dataclass
class ClassSpace:
    """Crop and condition catalogue with label-to-index lookups.

    ``conditions`` is the flat list of every ``crop___condition`` label, so its
    order defines the model's output classes; ``crops`` groups them by crop.
    """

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
    """Read and validate a ``classes.json`` file."""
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
    """Raise :class:`LabelSpaceError` if the class-space mapping is malformed."""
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
        expected = f"{item['crop_id']}{LABEL_SEPARATOR}{item['condition_id']}"
        if item["label"] != expected:
            raise LabelSpaceError(f"{source} label/id mismatch: {item['label']} != {expected}")
        if item["crop_id"] not in crop_ids:
            raise LabelSpaceError(f"{source} condition references unknown crop: {item}")
        if item["label"] in seen_labels:
            raise LabelSpaceError(f"{source} contains duplicate label: {item['label']}")
        seen_labels.add(item["label"])


def build_class_space(
    raw_dir: str | Path,
    output_file: str | Path,
    *,
    version: str,
) -> ClassSpace:
    """Build the class space directly from the dataset directory names.

    Each directory must be named ``crop___condition``. The result is validated,
    written to ``output_file`` and returned.
    """
    raw_path = Path(raw_dir)
    if not raw_path.is_dir():
        raise FileNotFoundError(f"Raw dataset is missing: {raw_path}")

    dataset_labels = sorted(
        entry.name
        for entry in raw_path.iterdir()
        if entry.is_dir() and not entry.name.startswith(".")
    )
    if not dataset_labels:
        raise LabelSpaceError(f"No class directories found in {raw_path}")

    crops: Dict[str, Dict[str, Any]] = {}
    conditions: List[Dict[str, Any]] = []
    seen_labels = set()
    for dataset_label in dataset_labels:
        label = dataset_label_to_label(dataset_label)
        if label in seen_labels:
            raise LabelSpaceError(f"Multiple dataset directories map to the same label: {label}")
        if LABEL_SEPARATOR not in label:
            raise LabelSpaceError(
                f"Dataset directory must use '{LABEL_SEPARATOR}': {dataset_label}"
            )
        crop_id, condition_id = label.split(LABEL_SEPARATOR, 1)
        if not crop_id or not condition_id:
            raise LabelSpaceError(
                f"Dataset directory must be 'crop{LABEL_SEPARATOR}condition': {dataset_label}"
            )
        seen_labels.add(label)
        crops.setdefault(
            crop_id,
            {
                "id": crop_id,
                "name_en": _display_name(crop_id),
                "name_ru": _display_name(crop_id),
            },
        )
        name = _display_name(condition_id)
        conditions.append(
            {
                "label": label,
                "crop_id": crop_id,
                "condition_id": condition_id,
                "is_healthy": condition_id == "healthy",
                "name_en": name,
                "name_ru": name,
            }
        )

    conditions.sort(key=lambda item: item["label"])
    result = {
        "version": str(version),
        "crops": [crops[crop_id] for crop_id in sorted(crops)],
        "conditions": conditions,
    }
    validate_class_space(result, source=str(output_file))

    output_path = Path(output_file)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return load_class_space(output_path)
