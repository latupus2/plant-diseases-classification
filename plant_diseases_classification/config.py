"""Hydra composition helpers used by the single CLI entry point."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable, Optional

from hydra import compose, initialize_config_dir
from omegaconf import DictConfig, OmegaConf

from plant_diseases_classification.paths import PROJECT_ROOT

CONFIG_DIR = PROJECT_ROOT / "configs"


def load_config(
    config_name: str,
    overrides: Optional[Iterable[str]] = None,
) -> DictConfig:
    """Compose a configuration without changing the process working directory."""
    if not (CONFIG_DIR / f"{config_name}.yaml").is_file():
        raise FileNotFoundError(f"Unknown Hydra config: {config_name}")
    with initialize_config_dir(config_dir=str(CONFIG_DIR), version_base="1.3"):
        cfg = compose(
            config_name=config_name,
            overrides=list(overrides or []),
        )
    project_root = Path(os.environ.get("PDC_ROOT", PROJECT_ROOT))
    OmegaConf.update(cfg, "paths.project_root", str(project_root))
    OmegaConf.resolve(cfg)
    return cfg
