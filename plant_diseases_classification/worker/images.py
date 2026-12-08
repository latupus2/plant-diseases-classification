"""Resolve job paths and read uploaded images."""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Union

from plant_diseases_classification.inference.preprocessing import ImageLoadError, load_image
from plant_diseases_classification.paths import PROJECT_ROOT

__all__ = ["ImageLoadError", "load_image", "resolve_image_path"]


def resolve_image_path(
    raw_path: Union[str, Path],
    *,
    upload_dir: Optional[Union[str, Path]] = None,
) -> Path:
    """Resolve a possibly relative job path against the upload and project dirs."""
    path = Path(raw_path)
    if path.is_absolute():
        return path
    candidates = []
    if upload_dir is not None:
        base = Path(upload_dir)
        candidates.append(base / path)
        candidates.append(base / path.name)
    candidates.append(Path.cwd() / path)
    candidates.append(PROJECT_ROOT / path)
    candidates.append(PROJECT_ROOT / "backend" / path)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0]
