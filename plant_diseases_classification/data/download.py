"""Dataset acquisition with DVC and an archive fallback.

The canonical source is ``merged_output4``.  It is stored in DVC; the archive
fallback exists for a fresh checkout where the local DVC remote is not
available.  No third-party datasets are downloaded or merged here.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from typing import Optional

from plant_diseases_classification.paths import ensure_directory

LOGGER = logging.getLogger(__name__)


class DataUnavailableError(RuntimeError):
    """Raised when the raw dataset cannot be restored."""


def ensure_dataset(cfg, *, force: bool = False) -> Path:
    """Return the raw dataset directory, restoring it if necessary."""
    raw_path = Path(cfg.data.raw_dataset)
    if _looks_like_dataset(raw_path) and not force:
        LOGGER.info("dataset already present: %s", raw_path)
        return raw_path

    root = Path(cfg.paths.project_root)
    if _pull_with_dvc(root):
        if _looks_like_dataset(raw_path):
            LOGGER.info("dataset restored from DVC: %s", raw_path)
            return raw_path

    archive_path = str(cfg.data.get("archive_path", "") or "").strip()
    archive_url = str(cfg.data.get("archive_url", "") or "").strip()
    if archive_path or archive_url:
        _restore_from_archive(raw_path, archive_path=archive_path, archive_url=archive_url)
        if _looks_like_dataset(raw_path):
            LOGGER.info("dataset restored from archive: %s", raw_path)
            return raw_path

    raise DataUnavailableError(
        "Raw dataset is missing and could not be restored.\n"
        f"Expected: {raw_path}\n"
        "Run `dvc pull data/raw.dvc`, or set PDC_DATASET_ARCHIVE to the local "
        "merged_dataset.rar/zip archive, or PDC_DATASET_ARCHIVE_URL to a "
        "downloadable archive."
    )


def download_data(cfg, *, force: bool = False) -> Path:
    """Backward-compatible public name used by train/infer entry points."""
    return ensure_dataset(cfg, force=force)


def _looks_like_dataset(path: Path) -> bool:
    if not path.is_dir():
        return False
    class_dirs = [entry for entry in path.iterdir() if entry.is_dir()]
    return len(class_dirs) >= 100


def _pull_with_dvc(root: Path) -> bool:
    dvc_file = root / "data" / "raw.dvc"
    if not dvc_file.is_file():
        LOGGER.warning("DVC metadata not found: %s", dvc_file)
        return False
    try:
        from dvc.repo import Repo

        repo = Repo(str(root))
        repo.pull(targets=["data/raw.dvc", "data/splits.dvc"], recursive=True)
        return True
    except Exception as exc:  # DVC raises several remote/cache errors
        LOGGER.warning("DVC pull failed: %s", exc)
        return False


def _restore_from_archive(raw_path: Path, *, archive_path: str, archive_url: str) -> None:
    destination = raw_path.parent
    ensure_directory(destination)
    temporary: Optional[Path] = None
    source: Optional[Path] = None
    if archive_path:
        candidate = Path(archive_path).expanduser()
        if candidate.is_file():
            source = candidate
    if source is None and archive_url:
        LOGGER.info("downloading dataset archive from %s", archive_url)
        handle = tempfile.NamedTemporaryFile(delete=False, suffix=".archive")
        temporary = Path(handle.name)
        handle.close()
        urllib.request.urlretrieve(archive_url, temporary)
        source = temporary

    if source is None:
        LOGGER.error("No readable dataset archive was configured")
        return

    LOGGER.info("extracting dataset archive: %s", source)
    try:
        if zipfile.is_zipfile(source):
            with zipfile.ZipFile(source) as archive:
                archive.extractall(destination)
        elif tarfile.is_tarfile(source):
            with tarfile.open(source) as archive:
                archive.extractall(destination, filter="data")
        else:
            _extract_with_bsdtar(source, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)

    extracted = destination / "merged_dataset"
    if not extracted.exists():
        candidates = [entry for entry in destination.iterdir() if entry.is_dir()]
        if len(candidates) == 1:
            candidates[0].rename(raw_path)
        else:
            raise DataUnavailableError(f"Archive did not contain merged_dataset: {source}")


def _extract_with_bsdtar(source: Path, destination: Path) -> None:
    tar_executable = shutil.which("tar")
    if not tar_executable:
        raise DataUnavailableError(
            f"Cannot extract {source}: install tar/bsdtar or use a zip archive"
        )
    subprocess.run(
        [tar_executable, "-xf", str(source), "-C", str(destination)],
        check=True,
    )
