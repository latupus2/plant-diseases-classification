"""TensorRT engine build from ONNX, using trtexec locally or in NVIDIA's image."""

from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path
from typing import List

from omegaconf import DictConfig

from plant_diseases_classification.data.labels import load_class_space
from plant_diseases_classification.paths import ensure_directory
from plant_diseases_classification.training.metadata import read_metadata, write_metadata

LOGGER = logging.getLogger(__name__)


def _shape(name: str, batch: int, image_size: int) -> str:
    return f"{name}:{int(batch)}x3x{int(image_size)}x{int(image_size)}"


def _trtexec_arguments(
    cfg: DictConfig,
    *,
    onnx_path: str,
    engine_path: str,
    executable: str = "trtexec",
) -> List[str]:
    """Assemble the ``trtexec`` command line from the export config."""
    image_size = int(cfg.data.image_size)
    arguments = [
        str(executable),
        f"--onnx={onnx_path}",
        f"--saveEngine={engine_path}",
        f"--minShapes={_shape(str(cfg.export.input_name), int(cfg.export.min_batch), image_size)}",
        f"--optShapes={_shape(str(cfg.export.input_name), int(cfg.export.opt_batch), image_size)}",
        f"--maxShapes={_shape(str(cfg.export.input_name), int(cfg.export.max_batch), image_size)}",
        f"--memPoolSize=workspace:{int(cfg.export.workspace_mb)}",
    ]
    precision = str(cfg.export.precision).lower()
    if precision == "fp16":
        arguments.append("--fp16")
    elif precision == "int8":
        arguments.append("--int8")
    elif precision == "best":
        arguments.append("--best")
    return arguments


def _run_local(cfg: DictConfig, onnx_file: Path, engine_file: Path) -> None:
    """Build the engine with a local ``trtexec`` executable."""
    executable = str(cfg.export.get("trtexec", "trtexec"))
    resolved = shutil.which(executable)
    if resolved is None:
        raise RuntimeError("trtexec is not installed")
    arguments = _trtexec_arguments(
        cfg,
        onnx_path=str(onnx_file),
        engine_path=str(engine_file),
        executable=resolved,
    )
    subprocess.run(arguments, check=True)


def _run_docker(cfg: DictConfig, onnx_file: Path, engine_file: Path) -> None:
    """Build the engine inside the NVIDIA TensorRT container."""
    docker = shutil.which("docker")
    if docker is None:
        raise RuntimeError("docker is not installed")
    onnx_dir = onnx_file.parent.resolve()
    engine_dir = ensure_directory(engine_file.parent).resolve()
    arguments = _trtexec_arguments(
        cfg,
        onnx_path="/onnx/model.onnx",
        engine_path="/trt/model.plan",
        executable=str(cfg.export.get("docker_trtexec", "trtexec")),
    )
    command = [
        docker,
        "run",
        "--rm",
        "--gpus",
        "all",
        "-v",
        f"{onnx_dir}:/onnx",
        "-v",
        f"{engine_dir}:/trt",
        str(cfg.export.docker_image),
        *arguments,
    ]
    LOGGER.info("running TensorRT build in %s", cfg.export.docker_image)
    subprocess.run(command, check=True)


def export_tensorrt(cfg: DictConfig) -> Path:
    """Build a TensorRT engine from ONNX and record it in the metadata.

    Tries a local ``trtexec`` first and falls back to Docker when
    ``export.use_gpu`` is enabled.
    """
    onnx_file = Path(str(cfg.onnx_model))
    if not onnx_file.is_file():
        raise FileNotFoundError(f"ONNX model not found: {onnx_file}. Run `pdc export-onnx` first.")
    engine_file = ensure_directory(Path(cfg.paths.tensorrt_dir)) / "model.plan"
    try:
        _run_local(cfg, onnx_file, engine_file)
    except (RuntimeError, subprocess.CalledProcessError) as local_error:
        if not bool(cfg.export.use_gpu):
            raise RuntimeError(
                "TensorRT export failed: trtexec is unavailable and GPU Docker "
                "execution is disabled (export.use_gpu=false)"
            ) from local_error
        LOGGER.warning("local trtexec failed (%s); trying the NVIDIA container", local_error)
        _run_docker(cfg, onnx_file, engine_file)
    if not engine_file.is_file():
        raise RuntimeError(f"TensorRT build finished without an engine: {engine_file}")

    class_space = load_class_space(cfg.data.classes_file)
    metadata_path = Path(cfg.paths.metadata_file)
    metadata = read_metadata(metadata_path)
    metadata["name"] = str(cfg.model.name)
    metadata["version"] = str(cfg.model.get("version", "1.0.0"))
    metadata["classes_version"] = str(class_space.version)
    metadata["num_crops"] = int(class_space.num_crops)
    metadata["num_conditions"] = int(class_space.num_conditions)
    exports = dict(metadata.get("exports") or {})
    exports["tensorrt"] = {
        "path": str(engine_file),
        "precision": str(cfg.export.precision),
        "min_batch": int(cfg.export.min_batch),
        "opt_batch": int(cfg.export.opt_batch),
        "max_batch": int(cfg.export.max_batch),
        "docker_image": str(cfg.export.docker_image),
    }
    metadata["exports"] = exports
    write_metadata(metadata, metadata_path)
    LOGGER.info("TensorRT engine written to %s", engine_file)
    return engine_file
