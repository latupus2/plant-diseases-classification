"""Model shape and checkpoint-normalization tests."""

from __future__ import annotations

import torch

from plant_diseases_classification.models.resnet50_twohead import (
    ResNet50TwoHead,
    extract_state_dict,
)


def test_forward_returns_two_head_logits() -> None:
    model = ResNet50TwoHead(num_crops=26, num_conditions=137, image_size=64)
    model.eval()
    with torch.inference_mode():
        crop_logits, condition_logits, features = model(torch.randn(1, 3, 64, 64))
    assert crop_logits.shape == (1, 26)
    assert condition_logits.shape == (1, 137)
    assert features["f3"].shape[1] == 1024
    assert features["f4"].shape[1] == 2048


def test_extract_state_dict_handles_lightning_and_ema() -> None:
    model = ResNet50TwoHead(num_crops=4, num_conditions=5, image_size=64)
    state = {"model." + key: value for key, value in model.state_dict().items()}
    checkpoint = {
        "state_dict": state,
        "ema_state_dict": {key.removeprefix("model."): value for key, value in state.items()},
    }
    normalized = extract_state_dict(checkpoint, prefer_ema=True)
    assert "stages.stem.0.weight" in normalized
    assert all(not key.startswith("model.") for key in normalized)
    assert len(normalized) == len(model.state_dict())
