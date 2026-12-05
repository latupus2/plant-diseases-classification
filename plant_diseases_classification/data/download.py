"""Dataset acquisition with DVC and an archive fallback.

The dataset is stored in DVC; the archive fallback exists for a fresh checkout
where the local DVC remote is not available.  The fallback archive carries both
the image tree and the frozen split (``splits/split.csv``).  No third-party
datasets are downloaded or merged here.
"""

from __future__ import annotations

import logging
from pathlib import Path

LOGGER = logging.getLogger(__name__)


class DataUnavailableError(RuntimeError):
    """Raised when the raw dataset cannot be restored."""


def ensure_dataset(cfg, *, force: bool = False, require_split: bool = False) -> Path:
    """Return the raw dataset directory, restoring it if necessary.

    ``require_split`` also requires the frozen split (``data/splits/split.csv``),
    which ships inside the dataset archive.  ``prepare-data`` sets it; training
    only needs the images.
    """
    raw_path = Path(cfg.data.raw_dataset)
    if _is_ready(raw_path, cfg, require_split=require_split) and not force:
        LOGGER.info("dataset already present: %s", raw_path)
        return raw_path

    root = Path(cfg.paths.project_root)
    if _pull_with_dvc(root):
        if _is_ready(raw_path, cfg, require_split=require_split):
            LOGGER.info("dataset restored from DVC: %s", raw_path)
            return raw_path

    archive_path = str(cfg.data.get("archive_path", "") or "").strip()
    archive_url = str(cfg.data.get("archive_url", "") or "").strip()
    if archive_path or archive_url:
        from plant_diseases_classification.data.archive import hydrate_dataset

        # A usable dataset would have been returned above, so the images are
        # absent or incomplete (replace them) or only the frozen split is
        # missing (install it without touching the images).
        hydrate_dataset(
            cfg,
            url=archive_url or None,
            archive=archive_path or None,
            force=force or not _looks_like_dataset(raw_path),
        )
        if _is_ready(raw_path, cfg, require_split=require_split):
            LOGGER.info("dataset restored from archive: %s", raw_path)
            return raw_path

    missing = "raw dataset" if not _looks_like_dataset(raw_path) else "frozen split"
    raise DataUnavailableError(
        f"The {missing} is missing and could not be restored.\n"
        f"Expected dataset: {raw_path}\n"
        "Run `pdc fetch-data --archive=...`, or `dvc pull`, or set "
        "PDC_DATASET_ARCHIVE(_URL) to a dataset archive that contains both "
        "merged_dataset/ and splits/."
    )


def download_data(cfg, *, force: bool = False, require_split: bool = False) -> Path:
    """Backward-compatible public name used by train/infer entry points."""
    return ensure_dataset(cfg, force=force, require_split=require_split)


def _is_ready(path: Path, cfg, *, require_split: bool) -> bool:
    if not _looks_like_dataset(path):
        return False
    if not require_split:
        return True
    split_file = cfg.data.get("split_file")
    return bool(split_file) and Path(str(split_file)).is_file()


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
