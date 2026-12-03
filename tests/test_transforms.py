"""Preprocessing tests for serving and training transforms."""

from __future__ import annotations

import numpy as np
from PIL import Image

from plant_diseases_classification.data.transforms import EvalTransform, TrainTransform
from plant_diseases_classification.inference.preprocessing import (
    ImageLoadError,
    compute_warnings,
    load_image,
    prepare_batch,
)

MEAN = [0.485, 0.456, 0.406]
STD = [0.229, 0.224, 0.225]


def test_eval_transform_center_crops_and_normalizes() -> None:
    image = Image.new("RGB", (320, 200), (200, 100, 50))
    array = EvalTransform(256, MEAN, STD)(image)
    assert array.shape == (3, 256, 256)
    assert array.dtype == np.float32
    assert np.isclose(array[0].mean(), (200 / 255 - MEAN[0]) / STD[0], atol=0.01)


def test_prepare_batch_adds_batch_dimension() -> None:
    batch = prepare_batch(
        Image.new("RGB", (512, 384), (10, 20, 30)),
        image_size=256,
        mean=MEAN,
        std=STD,
    )
    assert batch.shape == (1, 3, 256, 256)
    assert batch.flags["C_CONTIGUOUS"]


def test_train_transform_produces_the_same_shape() -> None:
    transform = TrainTransform(
        {
            "image_size": 128,
            "mean": MEAN,
            "std": STD,
            "augmentation": {
                "random_resized_crop_scale": [0.7, 1.0],
                "random_resized_crop_ratio": [0.75, 1.3333333333],
                "horizontal_flip_probability": 0.5,
                "rotation_degrees": 15.0,
                "brightness": 0.15,
                "contrast": 0.15,
                "saturation": 0.15,
            },
        }
    )
    assert transform(Image.new("RGB", (300, 400))).shape == (3, 128, 128)


def test_load_image_reads_rgb_and_rejects_non_images(tmp_path) -> None:
    valid = tmp_path / "leaf.png"
    Image.new("RGB", (64, 64), (1, 2, 3)).save(valid)
    image = load_image(valid)
    assert image.mode == "RGB"
    assert image.size == (64, 64)
    invalid = tmp_path / "broken.jpg"
    invalid.write_bytes(b"not an image")
    try:
        load_image(invalid)
    except ImageLoadError:
        pass
    else:
        raise AssertionError("load_image should reject malformed files")


def test_warnings_for_small_blurry_and_dark_images() -> None:
    image = Image.new("RGB", (64, 64), (0, 0, 0))
    warnings = compute_warnings(
        image,
        {
            "low_resolution_min_side": 384,
            "blurry_laplacian_var": 80.0,
            "too_dark_mean_brightness": 40.0,
        },
    )
    assert "low_resolution" in warnings
    assert "too_dark" in warnings
