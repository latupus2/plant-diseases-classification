"""Model metadata shared by export, serving and the worker."""

from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from omegaconf import DictConfig, OmegaConf

from plant_diseases_classification.data.labels import ClassSpace
from plant_diseases_classification.paths import PROJECT_ROOT, ensure_directory


def git_commit_id() -> str:
    """Return the current git commit hash, or ``unknown`` outside a repository."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def git_is_dirty() -> bool:
    """Return whether the working tree has uncommitted changes."""
    try:
        result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return bool(result.stdout.strip())


def build_metadata(
    cfg: DictConfig,
    class_space: ClassSpace,
    *,
    metrics: Optional[Dict[str, Any]] = None,
    checkpoint: Optional[str] = None,
) -> Dict[str, Any]:
    """Build the model metadata shared by export and serving.

    Includes class counts, preprocessing parameters, temperatures, thresholds,
    the checkpoint, optional metrics and the current git state.
    """
    metadata = {
        "name": str(cfg.model.name),
        "version": str(cfg.model.get("version", "1.0.0")),
        "classes_version": str(class_space.version),
        "num_crops": int(class_space.num_crops),
        "num_conditions": int(class_space.num_conditions),
        "image_size": int(cfg.data.image_size),
        "preprocessing": {
            "resize_short_side": int(cfg.data.image_size),
            "center_crop": int(cfg.data.image_size),
            "mean": [float(value) for value in cfg.data.mean],
            "std": [float(value) for value in cfg.data.std],
        },
        "temperatures": {
            "crop": float(cfg.inference.temperature_crop),
            "condition": float(cfg.inference.temperature_cond),
        },
        "thresholds": {
            "ok": float(cfg.inference.thresholds.ok),
            "uncertain": float(cfg.inference.thresholds.uncertain),
        },
        "classes_file": str(cfg.data.classes_file),
        "checkpoint": checkpoint,
        "metrics": metrics or {},
        "git_commit": git_commit_id(),
        "git_dirty": git_is_dirty(),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "exports": {},
    }
    return metadata


def write_metadata(metadata: Dict[str, Any], output_file: Path) -> Path:
    """Write metadata as pretty JSON, creating the parent directory."""
    path = Path(output_file)
    ensure_directory(path.parent)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(metadata, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return path


def read_metadata(path: Path) -> Dict[str, Any]:
    """Read metadata JSON, returning an empty dict when the file is absent."""
    file_path = Path(path)
    if not file_path.is_file():
        return {}
    with file_path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    return data if isinstance(data, dict) else {}


def update_metadata(path: Path, **updates: Any) -> Dict[str, Any]:
    """Merge ``updates`` into the metadata file and return the result."""
    metadata = read_metadata(path)
    metadata.update(updates)
    write_metadata(metadata, path)
    return metadata


def resolved_inference_config(cfg: DictConfig) -> Dict[str, Any]:
    return OmegaConf.to_container(cfg, resolve=True)  # type: ignore[return-value]


__all__ = [
    "build_metadata",
    "git_commit_id",
    "git_is_dirty",
    "read_metadata",
    "update_metadata",
    "write_metadata",
]
