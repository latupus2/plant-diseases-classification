"""Two-head ResNet-50 model used by training and serving."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import torch
import torch.nn as nn
import torch.nn.functional as F


class _Block(nn.Module):
    """Bottleneck block with names matching the reference checkpoints."""

    def __init__(self, in_channels: int, out_channels: int, stride: int, downsample: bool):
        super().__init__()
        mid_channels = out_channels // 4
        self.conv1 = nn.Conv2d(in_channels, mid_channels, kernel_size=1, bias=False)
        self.bn1 = nn.BatchNorm2d(mid_channels)
        self.relu1 = nn.ReLU()
        self.conv2 = nn.Conv2d(
            mid_channels, mid_channels, kernel_size=3, stride=stride, padding=1, bias=False
        )
        self.bn2 = nn.BatchNorm2d(mid_channels)
        self.relu2 = nn.ReLU()
        self.conv3 = nn.Conv2d(mid_channels, out_channels, kernel_size=1, bias=False)
        self.bn3 = nn.BatchNorm2d(out_channels)
        self.has_downsample = bool(downsample)
        if downsample:
            self.downsample = nn.Sequential(
                nn.Conv2d(in_channels, out_channels, kernel_size=1, stride=stride, bias=False),
                nn.BatchNorm2d(out_channels),
            )

    def forward(self, inputs: torch.Tensor) -> torch.Tensor:
        output = self.relu1(self.bn1(self.conv1(inputs)))
        output = self.relu2(self.bn2(self.conv2(output)))
        output = self.bn3(self.conv3(output))
        residual = self.downsample(inputs) if self.has_downsample else inputs
        return F.relu(output + residual)


class _Stem(nn.Module):
    """First conv/pool block, named to match the reference checkpoints."""

    def __init__(self) -> None:
        super().__init__()
        self.add_module("0", nn.Conv2d(3, 64, kernel_size=7, stride=2, padding=3, bias=False))
        self.add_module("1", nn.BatchNorm2d(64))
        self.add_module("2", nn.ReLU())
        self.add_module("3", nn.MaxPool2d(kernel_size=3, stride=2, padding=1))

    def forward(self, inputs: torch.Tensor) -> torch.Tensor:
        output = self.get_submodule("0")(inputs)
        output = self.get_submodule("1")(output)
        output = self.get_submodule("2")(output)
        return self.get_submodule("3")(output)


class _Stages(nn.Module):
    """The four residual stages of ResNet-50."""

    def __init__(self) -> None:
        super().__init__()
        self.stem = _Stem()
        self.layer1 = nn.Sequential(
            _Block(64, 256, stride=1, downsample=True),
            _Block(256, 256, stride=1, downsample=False),
            _Block(256, 256, stride=1, downsample=False),
        )
        self.layer2 = nn.Sequential(
            _Block(256, 512, stride=2, downsample=True),
            _Block(512, 512, stride=1, downsample=False),
            _Block(512, 512, stride=1, downsample=False),
            _Block(512, 512, stride=1, downsample=False),
        )
        self.layer3 = nn.Sequential(
            _Block(512, 1024, stride=2, downsample=True),
            *[_Block(1024, 1024, stride=1, downsample=False) for _ in range(5)],
        )
        self.layer4 = nn.Sequential(
            _Block(1024, 2048, stride=2, downsample=True),
            _Block(2048, 2048, stride=1, downsample=False),
            _Block(2048, 2048, stride=1, downsample=False),
        )


def _geometric_mean(feature: torch.Tensor, degree: float) -> torch.Tensor:
    """GeM pooling over the spatial dimensions, using a sign-safe power."""
    powered = feature.float().pow(float(degree))
    total = powered.mean(dim=tuple(range(2, feature.dim())))
    root = torch.abs(total) ** (1.0 / float(degree))
    return torch.sign(total) * root


class ResNet50TwoHead(nn.Module):
    """ResNet-50 backbone with crop and condition classification heads."""

    def __init__(
        self,
        *,
        num_crops: int,
        num_conditions: int,
        image_size: int = 256,
        dropout_crop: float = 0.2,
        dropout_condition: float = 0.3,
        gem_p: float = 3.0,
    ):
        super().__init__()
        self.num_crops = int(num_crops)
        self.num_conditions = int(num_conditions)
        self.image_size = int(image_size)
        self.gem_p = float(gem_p)
        self.stages = _Stages()
        self.crop_head = nn.Sequential(
            nn.Dropout(float(dropout_crop)),
            nn.Linear(2048, self.num_crops),
        )
        self.cond_head = nn.Sequential(
            nn.LayerNorm(3072),
            nn.Dropout(float(dropout_condition)),
            nn.Linear(3072, self.num_conditions),
        )

    def forward(
        self, inputs: torch.Tensor
    ) -> Tuple[torch.Tensor, torch.Tensor, Dict[str, torch.Tensor]]:
        """Return crop logits, condition logits and the raw ``f3``/``f4`` maps.

        The crop head pools ``f4`` with global average pooling; the condition
        head concatenates GeM-pooled ``f3`` with the same ``f4`` features.
        """
        features = self.stages.stem(inputs)
        features = self.stages.layer1(features)
        features = self.stages.layer2(features)
        f3 = self.stages.layer3(features)
        f4 = self.stages.layer4(f3)
        gap_f4 = f4.mean(dim=tuple(range(2, f4.dim())))
        gem_f3 = _geometric_mean(f3, self.gem_p)
        crop_logits = self.crop_head(gap_f4)
        condition_logits = self.cond_head(torch.cat([gem_f3, gap_f4], dim=-1))
        return crop_logits, condition_logits, {"f3": f3, "f4": f4}


def softmax_temperature(logits: torch.Tensor, temperature: float) -> torch.Tensor:
    """Softmax with a guard against zero or negative temperature."""
    value = float(temperature) if temperature and float(temperature) > 0 else 1.0
    return torch.softmax(logits / value, dim=-1)


def extract_state_dict(checkpoint: Any, *, prefer_ema: bool = True) -> Dict[str, torch.Tensor]:
    """Normalize Lightning/raw checkpoint formats and strip the ``model.`` prefix."""
    if isinstance(checkpoint, dict) and "state_dict" in checkpoint:
        state = checkpoint["state_dict"]
    elif isinstance(checkpoint, dict) and isinstance(checkpoint.get("model"), dict):
        state = checkpoint["model"]
    elif isinstance(checkpoint, dict):
        state = checkpoint
    else:
        raise ValueError(f"Unsupported checkpoint type: {type(checkpoint)!r}")

    if prefer_ema and isinstance(checkpoint, dict) and "ema_state_dict" in checkpoint:
        state = checkpoint["ema_state_dict"]

    normalized = {}
    for key, value in state.items():
        name = key
        if name.startswith("model."):
            name = name[len("model.") :]
        if name.startswith("module."):
            name = name[len("module.") :]
        normalized[name] = value
    return normalized


def load_model_from_checkpoint(
    checkpoint_path: str | Path,
    *,
    num_crops: int,
    num_conditions: int,
    image_size: int = 256,
    dropout_crop: float = 0.2,
    dropout_condition: float = 0.3,
    gem_p: float = 3.0,
    prefer_ema: bool = True,
    device: Optional[str] = None,
) -> ResNet50TwoHead:
    """Build a model and load weights from a Lightning or raw checkpoint.

    Loads onto CPU first, prefers EMA weights when available, then moves the
    model to ``device`` (auto-detected when omitted) and switches to eval mode.
    """
    checkpoint = torch.load(str(checkpoint_path), map_location="cpu", weights_only=False)
    state = extract_state_dict(checkpoint, prefer_ema=prefer_ema)
    model = ResNet50TwoHead(
        num_crops=num_crops,
        num_conditions=num_conditions,
        image_size=image_size,
        dropout_crop=dropout_crop,
        dropout_condition=dropout_condition,
        gem_p=gem_p,
    )
    model.load_state_dict(state, strict=True)
    if device is None:
        device = "cuda" if torch.cuda.is_available() else "cpu"
    model.to(device)
    model.eval()
    return model
