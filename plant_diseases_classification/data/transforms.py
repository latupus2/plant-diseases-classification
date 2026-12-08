"""Pillow/NumPy transforms used by training and export validation."""

from __future__ import annotations

import math
import random
from typing import Any, Mapping, Sequence

import numpy as np
from PIL import Image, ImageEnhance, ImageOps

IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)


def _orient(image: Image.Image) -> Image.Image:
    """Apply the EXIF orientation, tolerating malformed EXIF blocks."""
    try:
        return ImageOps.exif_transpose(image)
    except (TypeError, ValueError, OSError):
        return image


def _resize_shorter(image: Image.Image, size: int) -> Image.Image:
    width, height = image.size
    short_side = min(width, height)
    if short_side == size:
        return image
    scale = float(size) / float(short_side)
    new_size = (
        max(size, int(round(width * scale))),
        max(size, int(round(height * scale))),
    )
    return image.resize(new_size, Image.Resampling.BILINEAR)


def _center_crop(image: Image.Image, size: int) -> Image.Image:
    width, height = image.size
    left = max(0, (width - size) // 2)
    top = max(0, (height - size) // 2)
    return image.crop((left, top, left + size, top + size))


def _random_resized_crop(
    image: Image.Image,
    size: int,
    scale: Sequence[float],
    ratio: Sequence[float],
) -> Image.Image:
    """Random crop by area scale and aspect ratio, then resize to ``size``.

    Falls back to a center crop if no valid crop is found in ten attempts.
    """
    width, height = image.size
    area = width * height
    for _attempt in range(10):
        target_area = random.uniform(float(scale[0]), float(scale[1])) * area
        aspect = math.exp(random.uniform(math.log(float(ratio[0])), math.log(float(ratio[1]))))
        crop_width = int(round(math.sqrt(target_area * aspect)))
        crop_height = int(round(math.sqrt(target_area / aspect)))
        if 0 < crop_width <= width and 0 < crop_height <= height:
            left = random.randint(0, width - crop_width)
            top = random.randint(0, height - crop_height)
            crop = image.crop((left, top, left + crop_width, top + crop_height))
            return crop.resize((size, size), Image.Resampling.BILINEAR)
    return _center_crop(_resize_shorter(image, size), size)


def _apply_color_jitter(
    image: Image.Image,
    brightness: float,
    contrast: float,
    saturation: float,
) -> Image.Image:
    if brightness > 0:
        image = ImageEnhance.Brightness(image).enhance(
            random.uniform(1.0 - brightness, 1.0 + brightness)
        )
    if contrast > 0:
        image = ImageEnhance.Contrast(image).enhance(random.uniform(1.0 - contrast, 1.0 + contrast))
    if saturation > 0:
        image = ImageEnhance.Color(image).enhance(
            random.uniform(1.0 - saturation, 1.0 + saturation)
        )
    return image


def _to_chw(image: Image.Image, mean: Sequence[float], std: Sequence[float]) -> np.ndarray:
    """Normalize with ``mean``/``std`` and return a contiguous CHW array."""
    array = np.asarray(image, dtype=np.float32) / 255.0
    mean_array = np.asarray(mean, dtype=np.float32)
    std_array = np.asarray(std, dtype=np.float32)
    array = (array - mean_array) / std_array
    return np.ascontiguousarray(array.transpose(2, 0, 1), dtype=np.float32)


class EvalTransform:
    """Deterministic resize-shortest-side, center-crop and normalize to CHW."""

    def __init__(self, image_size: int, mean: Sequence[float], std: Sequence[float]):
        self.image_size = int(image_size)
        self.mean = tuple(float(value) for value in mean)
        self.std = tuple(float(value) for value in std)

    def __call__(self, image: Image.Image) -> np.ndarray:
        oriented = _orient(image).convert("RGB")
        resized = _resize_shorter(oriented, self.image_size)
        cropped = _center_crop(resized, self.image_size)
        return _to_chw(cropped, self.mean, self.std)


class TrainTransform:
    """Configurable augmentation pipeline producing a normalized CHW array."""

    def __init__(self, cfg: Mapping[str, Any]):
        self.image_size = int(cfg["image_size"])
        self.mean = tuple(float(value) for value in cfg["mean"])
        self.std = tuple(float(value) for value in cfg["std"])
        augmentation = cfg.get("augmentation") or {}
        self.scale = tuple(float(value) for value in augmentation["random_resized_crop_scale"])
        self.ratio = tuple(float(value) for value in augmentation["random_resized_crop_ratio"])
        self.flip_probability = float(augmentation["horizontal_flip_probability"])
        self.rotation_degrees = float(augmentation["rotation_degrees"])
        self.brightness = float(augmentation["brightness"])
        self.contrast = float(augmentation["contrast"])
        self.saturation = float(augmentation["saturation"])

    def __call__(self, image: Image.Image) -> np.ndarray:
        oriented = _orient(image).convert("RGB")
        cropped = _random_resized_crop(oriented, self.image_size, self.scale, self.ratio)
        if random.random() < self.flip_probability:
            cropped = cropped.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        if self.rotation_degrees > 0:
            angle = random.uniform(-self.rotation_degrees, self.rotation_degrees)
            cropped = cropped.rotate(angle, resample=Image.Resampling.BILINEAR, expand=False)
        cropped = _apply_color_jitter(cropped, self.brightness, self.contrast, self.saturation)
        return _to_chw(cropped, self.mean, self.std)


def build_train_transform(cfg: Mapping[str, Any]) -> TrainTransform:
    """Create the training transform from the data config."""
    return TrainTransform(cfg)


def build_eval_transform(cfg: Mapping[str, Any]) -> EvalTransform:
    """Create the deterministic evaluation transform from the data config."""
    return EvalTransform(int(cfg["image_size"]), cfg["mean"], cfg["std"])
