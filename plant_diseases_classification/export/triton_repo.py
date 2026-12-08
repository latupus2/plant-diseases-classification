"""Generate a Triton model repository from an ONNX file or TensorRT plan."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import Dict

from omegaconf import DictConfig

from plant_diseases_classification.data.labels import load_class_space
from plant_diseases_classification.paths import ensure_directory
from plant_diseases_classification.training.metadata import read_metadata, write_metadata

LOGGER = logging.getLogger(__name__)


def _model_config_text(cfg: DictConfig, class_space) -> str:
    """Render the ``config.pbtxt`` describing inputs, outputs and the instance group."""
    model_name = str(cfg.triton.model_name)
    platform = str(cfg.triton.platform)
    max_batch = int(cfg.triton.max_batch_size)
    image_size = int(cfg.data.image_size)
    instance_kind = "KIND_GPU" if str(cfg.triton.device).lower() == "gpu" else "KIND_CPU"
    return f"""name: "{model_name}"
platform: "{platform}"
max_batch_size: {max_batch}
input [
  {{
    name: "{cfg.inference.input_name}"
    data_type: TYPE_FP32
    dims: [3, {image_size}, {image_size}]
  }}
]
output [
  {{
    name: "{cfg.inference.crop_output_name}"
    data_type: TYPE_FP32
    dims: [{int(class_space.num_crops)}]
  }},
  {{
    name: "{cfg.inference.condition_output_name}"
    data_type: TYPE_FP32
    dims: [{int(class_space.num_conditions)}]
  }}
]
instance_group [
  {{
    kind: {instance_kind}
    count: 1
  }}
]
"""


def build_triton_repo(cfg: DictConfig) -> Path:
    """Copy the chosen model into a Triton repository layout.

    Writes ``<model>/1/<file>``, ``config.pbtxt`` and a copy of ``classes.json``,
    then records the repository in the metadata.
    """
    backend = str(cfg.triton.backend).lower()
    source = Path(str(cfg.get("onnx_model", "")))
    model_filename = str(cfg.triton.model_filename)
    if backend == "tensorrt":
        source = Path(str(cfg.get("tensorrt_model", "")))
    if not source.is_file():
        raise FileNotFoundError(
            f"Source model for the Triton repository not found: {source}. "
            "Run the corresponding export command first."
        )

    class_space = load_class_space(cfg.data.classes_file)
    repository = ensure_directory(Path(cfg.paths.triton_repo_dir))
    model_dir = repository / str(cfg.triton.model_name)
    version_dir = ensure_directory(model_dir / "1")
    destination = version_dir / model_filename
    shutil.copy2(source, destination)
    config_path = model_dir / "config.pbtxt"
    config_path.write_text(_model_config_text(cfg, class_space), encoding="utf-8")
    classes_copy = model_dir / "classes.json"
    shutil.copy2(Path(cfg.data.classes_file), classes_copy)

    metadata = read_metadata(Path(cfg.paths.metadata_file))
    exports = dict(metadata.get("exports") or {})
    exports["triton_repo"] = {
        "path": str(repository),
        "backend": backend,
        "model_version": 1,
    }
    metadata["exports"] = exports
    write_metadata(metadata, Path(cfg.paths.metadata_file))
    LOGGER.info(
        "Triton repository written to %s (backend=%s, model=%s)",
        repository,
        backend,
        cfg.triton.model_name,
    )
    return repository


def repository_summary(repository: Path) -> Dict[str, str]:
    """List the repository files as a comma-separated string."""
    repository = Path(repository)
    files = sorted(
        str(path.relative_to(repository)).replace("\\", "/")
        for path in repository.rglob("*")
        if path.is_file()
    )
    return {"repository": str(repository), "files": ", ".join(files)}
