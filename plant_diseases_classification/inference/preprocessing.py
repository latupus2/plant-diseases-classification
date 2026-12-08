"""Image loading, quality warnings and model preprocessing."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence

import numpy as np
from PIL import Image, ImageOps, ImageStat

from plant_diseases_classification.data.transforms import EvalTransform
from plant_diseases_classification.inference.types import ModelError

LOGGER = logging.getLogger(__name__)
DEFAULT_MAX_PIXELS = 40_000_000
_EXIF_ORIENTATION_TAG = 0x0112
_EXIF_TRANSPOSE = {
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_90,
}


class ImageLoadError(ModelError):
    """Raised when an uploaded file cannot be read as an image."""


def apply_exif_orientation(image: Image.Image) -> Image.Image:
    """Rotate/flip according to EXIF, falling back to the raw orientation tag."""
    try:
        return ImageOps.exif_transpose(image)
    except Exception:
        LOGGER.debug("malformed EXIF block; falling back to the orientation tag", exc_info=True)
    try:
        orientation = int(image.getexif().get(_EXIF_ORIENTATION_TAG, 1) or 1)
    except Exception:
        return image
    operation = _EXIF_TRANSPOSE.get(orientation)
    return image.transpose(operation) if operation is not None else image


def load_image(path: Path, *, max_pixels: int = DEFAULT_MAX_PIXELS) -> Image.Image:
    """Open an image, apply EXIF orientation, return an RGB copy.

    Rejects files that cannot be decoded or exceed ``max_pixels``.
    """
    file_path = Path(path)
    if not file_path.is_file():
        raise ImageLoadError(f"file not found: {file_path}")
    try:
        with Image.open(file_path) as image:
            if image.width * image.height > int(max_pixels):
                raise ImageLoadError(
                    f"image too large: {image.width}x{image.height} " f"(limit {max_pixels} pixels)"
                )
            oriented = apply_exif_orientation(image)
            rgb = oriented.convert("RGB")
            rgb.load()
            return rgb.copy()
    except ImageLoadError:
        raise
    except Exception as exc:
        raise ImageLoadError(f"cannot decode image {file_path}: {exc}") from exc


def compute_warnings(image: Image.Image, warn_cfg: Mapping[str, Any]) -> List[str]:
    """Return quality flags such as ``low_resolution``, ``blurry`` and ``too_dark``."""
    warnings: List[str] = []
    width, height = image.size
    if min(width, height) < int(warn_cfg.get("low_resolution_min_side", 384)):
        warnings.append("low_resolution")
    try:
        gray = image.convert("L")
        array = np.asarray(gray, dtype=np.float32)
        if array.size:
            laplacian = (
                -4.0 * array[1:-1, 1:-1]
                + array[:-2, 1:-1]
                + array[2:, 1:-1]
                + array[1:-1, :-2]
                + array[1:-1, 2:]
            )
            variance = float(laplacian.var()) if laplacian.size else 0.0
            if variance < float(warn_cfg.get("blurry_laplacian_var", 80.0)):
                warnings.append("blurry")
    except Exception:
        LOGGER.debug("blur heuristic failed", exc_info=True)
    try:
        statistics = ImageStat.Stat(image.convert("L"))
        brightness = float(statistics.mean[0]) if statistics.mean else 0.0
        if brightness < float(warn_cfg.get("too_dark_mean_brightness", 40.0)):
            warnings.append("too_dark")
    except Exception:
        LOGGER.debug("brightness heuristic failed", exc_info=True)
    return warnings


def build_eval_transform(
    image_size: int,
    mean: Sequence[float],
    std: Sequence[float],
) -> EvalTransform:
    return EvalTransform(int(image_size), mean, std)


def prepare_batch(
    image: Image.Image,
    *,
    image_size: int,
    mean: Sequence[float],
    std: Sequence[float],
) -> np.ndarray:
    """Apply the eval transform and add a leading batch dimension."""
    transform = build_eval_transform(image_size, mean, std)
    array = transform(image)
    return np.ascontiguousarray(array[None, ...], dtype=np.float32)


def source_image_dict(image: Image.Image) -> Dict[str, int]:
    width, height = image.size
    return {"width": int(width), "height": int(height)}
