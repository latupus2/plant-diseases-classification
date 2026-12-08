"""Download and unpack a dataset archive, then hydrate the local DVC cache.

The dataset itself is distributed as a single public archive (for example on
Google Drive).  DVC only sees the unpacked directory: ``dvc add`` hashes it and
copies the objects into ``.dvc/cache``, so later ``dvc checkout`` calls work
without any remote.

The archive is expected to contain both the image tree and the frozen split::

    merged_dataset/<class>/<image>
    splits/split.csv
    splits/params.json
    splits/report.md

``manifest.csv`` and ``stats.json`` are derived and may be omitted; when they
are present they are installed as well.
"""

from __future__ import annotations

import hashlib
import inspect
import logging
import re
import shutil
import subprocess
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Dict, Optional

LOGGER = logging.getLogger(__name__)

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}
SPLIT_FILENAMES = ("split.csv", "manifest.csv", "params.json", "report.md", "stats.json")
GDRIVE_HOSTS = {"drive.google.com", "drive.usercontent.google.com"}
GDRIVE_ID_PATTERNS = (
    re.compile(r"/file/d/([A-Za-z0-9_-]{10,})"),
    re.compile(r"[?&]id=([A-Za-z0-9_-]{10,})"),
)
CHUNK_SIZE = 8 * 1024 * 1024
PROGRESS_STEP = 256 * 1024 * 1024


class DataArchiveError(RuntimeError):
    """Raised when a dataset archive cannot be downloaded or unpacked."""


def resolve_archive_url(url: str) -> str:
    """Turn a Google Drive share link into a direct download URL.

    Other URLs are returned unchanged.
    """
    value = url.strip()
    if not value:
        raise DataArchiveError("Archive URL is empty")
    parsed = urllib.parse.urlparse(value)
    if parsed.netloc not in GDRIVE_HOSTS:
        return value
    if "usercontent" in parsed.netloc and "id=" in parsed.query:
        return value
    for pattern in GDRIVE_ID_PATTERNS:
        match = pattern.search(value)
        if match:
            file_id = match.group(1)
            return (
                "https://drive.usercontent.google.com/download"
                f"?id={file_id}&export=download&confirm=t"
            )
    raise DataArchiveError(
        "Could not extract a Google Drive file id from the link. "
        "Use a link like https://drive.google.com/file/d/<id>/view"
    )


def guess_archive_name(url: str, *, default: str = "merged_dataset.zip") -> str:
    """Pick a stable local file name for an archive URL."""
    parsed = urllib.parse.urlparse(url)
    name = Path(parsed.path).name
    if not name or name in {"download", "view", "uc", "open"}:
        return default
    return name


def download_archive(
    url: str,
    destination: str | Path,
    *,
    sha256: Optional[str] = None,
    chunk_size: int = CHUNK_SIZE,
    progress_step: int = PROGRESS_STEP,
) -> Path:
    """Download an archive with HTTP range resume and optional SHA-256 check."""
    direct_url = resolve_archive_url(url)
    target = Path(destination)
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(f"{target.name}.part")

    resume_from = part.stat().st_size if part.exists() else 0
    headers = {
        "User-Agent": "plant-diseases-classification/1.0",
        "Accept-Encoding": "identity",
    }
    if resume_from:
        headers["Range"] = f"bytes={resume_from}-"
        LOGGER.info("resuming download at %s bytes", f"{resume_from:,}")

    request = urllib.request.Request(direct_url, headers=headers)
    try:
        response = urllib.request.urlopen(request, timeout=120)
    except urllib.error.HTTPError as exc:
        if exc.code == 416 and part.exists():
            LOGGER.info("server reports the partial download is already complete")
            part.replace(target)
            _verify_sha256(target, sha256)
            return target
        raise DataArchiveError(f"Download failed with HTTP {exc.code}: {direct_url}") from exc
    except urllib.error.URLError as exc:
        raise DataArchiveError(f"Download failed: {direct_url}: {exc.reason}") from exc

    with response:
        content_type = response.headers.get("Content-Type", "")
        disposition = response.headers.get("Content-Disposition", "")
        if content_type.startswith("text/html") and "attachment" not in disposition.lower():
            raise DataArchiveError(
                "The server returned an HTML page instead of an archive. "
                "For Google Drive use a direct file link or run with `gdown`."
            )

        status = getattr(response, "status", 200)
        if resume_from and status != 206:
            LOGGER.warning("server ignored the Range header; restarting the download")
            resume_from = 0
        mode = "ab" if resume_from and status == 206 else "wb"

        total = _response_total(response, resume_from)
        downloaded = resume_from
        next_report = downloaded + progress_step
        started = time.monotonic()

        with part.open(mode) as handle:
            while True:
                chunk = response.read(chunk_size)
                if not chunk:
                    break
                handle.write(chunk)
                downloaded += len(chunk)
                if downloaded >= next_report:
                    _log_progress(downloaded, total, started)
                    next_report += progress_step

    if total is not None and part.stat().st_size != total:
        raise DataArchiveError(
            f"Incomplete download: expected {total:,} bytes, got {part.stat().st_size:,}"
        )

    part.replace(target)
    _verify_sha256(target, sha256)
    LOGGER.info("downloaded %s (%s bytes)", target, f"{target.stat().st_size:,}")
    return target


def extract_archive(archive: str | Path, destination: str | Path) -> None:
    """Extract zip, tar or any format supported by the system bsdtar."""
    source = Path(archive)
    target = Path(destination)
    target.mkdir(parents=True, exist_ok=True)

    if zipfile.is_zipfile(source):
        _safe_extract_zip(source, target)
        return
    if tarfile.is_tarfile(source):
        _safe_extract_tar(source, target)
        return

    tar_executable = shutil.which("tar")
    if not tar_executable:
        raise DataArchiveError(f"Cannot extract {source}: install tar/bsdtar or use a zip archive")
    result = subprocess.run(
        [tar_executable, "-xf", str(source), "-C", str(target)],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise DataArchiveError(
            f"Failed to extract {source}: {result.stderr.strip() or 'unknown error'}"
        )


def find_dataset_root(
    staging: str | Path,
    *,
    expected_name: str = "merged_dataset",
    min_classes: int = 1,
) -> Path:
    """Locate the dataset directory inside an extracted archive.

    Archives may contain ``merged_dataset/``, a single differently named
    directory, or the class directories directly at the archive root.
    """
    root = Path(staging)
    candidate = root / expected_name
    if candidate.is_dir():
        return candidate
    directories = [entry for entry in root.iterdir() if entry.is_dir()]
    if len(directories) == 1:
        return directories[0]
    if min_classes > 1 and len(directories) >= min_classes:
        return root
    raise DataArchiveError(
        f"Archive must contain a single top-level directory or {expected_name}/; "
        f"found: {[entry.name for entry in directories]}"
    )


def validate_dataset(root: str | Path, *, min_classes: int = 1) -> Dict[str, Any]:
    """Check that the directory looks like a class-per-folder image dataset."""
    dataset = Path(root)
    if not dataset.is_dir():
        raise DataArchiveError(f"Dataset directory is missing: {dataset}")

    class_dirs = sorted(
        entry for entry in dataset.iterdir() if entry.is_dir() and not entry.name.startswith(".")
    )
    if len(class_dirs) < min_classes:
        raise DataArchiveError(
            f"Expected at least {min_classes} class directories in {dataset}, "
            f"found {len(class_dirs)}"
        )

    images = 0
    empty_classes = []
    for class_dir in class_dirs:
        class_images = sum(
            1
            for path in class_dir.rglob("*")
            if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
        )
        if class_images == 0:
            empty_classes.append(class_dir.name)
        images += class_images

    if empty_classes:
        preview = ", ".join(empty_classes[:5])
        raise DataArchiveError(f"Classes without images: {preview}")
    if images == 0:
        raise DataArchiveError(f"No images found in {dataset}")

    return {"classes": len(class_dirs), "images": images}


def _find_splits_root(staging: Path) -> Optional[Path]:
    """Return the archive's top-level ``splits/`` directory, if present."""
    candidate = staging / "splits"
    if (candidate / "split.csv").is_file():
        return candidate
    return None


def _install_splits(source: Path, destination: Path) -> Optional[Path]:
    """Copy the known frozen-split files into ``destination``."""
    destination.mkdir(parents=True, exist_ok=True)
    copied = []
    for name in SPLIT_FILENAMES:
        candidate = source / name
        if candidate.is_file():
            shutil.copy2(candidate, destination / name)
            copied.append(name)
    if not copied:
        return None
    LOGGER.info("installed split files into %s: %s", destination, ", ".join(copied))
    return destination


def hydrate_dataset(
    cfg,
    *,
    url: Optional[str] = None,
    archive: Optional[str] = None,
    sha256: Optional[str] = None,
    force: bool = False,
    filter_split: bool = False,
) -> Dict[str, Any]:
    """Download, unpack and install a dataset, then add it to the DVC cache."""
    raw_dir = Path(str(cfg.data.raw_dataset))
    project_root = Path(str(cfg.paths.project_root))
    archive_url = str(url or cfg.get("url") or cfg.data.get("archive_url") or "").strip()
    local_archive = str(archive or cfg.get("archive") or cfg.data.get("archive_path") or "").strip()

    downloads_dir = Path(
        str(cfg.get("downloads_dir") or (Path(str(cfg.paths.artifacts_dir)) / "downloads"))
    )
    if local_archive:
        archive_path = Path(local_archive).expanduser()
        if not archive_path.is_file():
            raise DataArchiveError(f"Archive file is missing: {archive_path}")
        LOGGER.info("using local archive %s", archive_path)
    else:
        if not archive_url:
            raise DataArchiveError(
                "No archive source. Pass --url=.../--archive=... "
                "or set PDC_DATASET_ARCHIVE(_URL)."
            )
        archive_name = str(cfg.get("archive_name") or guess_archive_name(archive_url))
        archive_path = downloads_dir / archive_name
        LOGGER.info("fetching dataset archive from %s", archive_url)
        download_archive(archive_url, archive_path, sha256=sha256 or cfg.get("sha256"))

    staging = downloads_dir / f"extract-{time.strftime('%Y%m%d-%H%M%S')}"
    if staging.exists():
        shutil.rmtree(staging)
    LOGGER.info("extracting %s to %s", archive_path, staging)
    extract_archive(archive_path, staging)

    min_classes = int(cfg.get("min_classes", 100))
    dataset_root = find_dataset_root(staging, min_classes=min_classes)
    splits_root = _find_splits_root(staging)
    if splits_root is not None and dataset_root.resolve() == staging.resolve():
        raise DataArchiveError(
            "Archive contains 'splits/' but the dataset is not under a top-level "
            "'merged_dataset/' directory. Expected layout: merged_dataset/<class>/<image> "
            "and splits/split.csv."
        )
    counts = validate_dataset(dataset_root, min_classes=min_classes)
    LOGGER.info("archive contains %s classes and %s images", counts["classes"], counts["images"])

    backup: Optional[Path] = None
    install_split_only = False
    if raw_dir.exists():
        if not force:
            existing_classes = (
                sum(1 for entry in raw_dir.iterdir() if entry.is_dir()) if raw_dir.is_dir() else 0
            )
            if splits_root is not None and existing_classes >= min_classes:
                LOGGER.info(
                    "dataset already present at %s; installing the frozen split only",
                    raw_dir,
                )
                install_split_only = True
            else:
                raise DataArchiveError(
                    f"Dataset already exists: {raw_dir}. Re-run with --force to replace it."
                )
        else:
            backup_dir = Path(str(cfg.paths.artifacts_dir)) / "backup"
            backup_dir.mkdir(parents=True, exist_ok=True)
            backup = backup_dir / f"{raw_dir.name}-{time.strftime('%Y%m%d-%H%M%S')}"
            LOGGER.info("moving the existing dataset to %s", backup)
            raw_dir.rename(backup)

    if not install_split_only:
        raw_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(dataset_root), str(raw_dir))

    split_setting = cfg.data.get("split_file")
    split_file = Path(str(split_setting)) if split_setting else None
    installed_splits: Optional[Path] = None
    if splits_root is not None and split_file is not None:
        installed_splits = _install_splits(splits_root, split_file.parent)
    elif split_file is None or not split_file.is_file():
        LOGGER.warning(
            "Archive has no 'splits/' directory and no frozen split is configured; "
            "`pdc prepare-data` will fail until a frozen split is provided."
        )

    shutil.rmtree(staging, ignore_errors=True)

    split_stats: Optional[Dict[str, Any]] = None
    if filter_split:
        if split_file is not None and split_file.is_file():
            from plant_diseases_classification.data.split_filter import filter_split as run_filter

            split_stats = run_filter(split_file, raw_dir, split_file)
        else:
            LOGGER.warning("split file is missing, skipping split filtering: %s", split_file)

    dvc_added = _add_to_dvc(project_root, raw_dir.parent)
    return {
        "dataset": str(raw_dir),
        "classes": counts["classes"],
        "images": counts["images"],
        "archive": str(archive_path),
        "backup": str(backup) if backup else None,
        "split": split_stats,
        "splits": str(installed_splits) if installed_splits else None,
        "dvc_added": dvc_added,
    }


def _add_to_dvc(project_root: Path, target: Path) -> bool:
    """Add the restored dataset to the local DVC cache; returns success."""
    try:
        from dvc.repo import Repo

        repo = Repo(str(project_root))
        relative = target.relative_to(project_root).as_posix()
        LOGGER.info("adding %s to the local DVC cache", relative)
        repo.add(relative)
        return True
    except Exception as exc:  # DVC is optional for training itself
        LOGGER.warning("dvc add failed: %s", exc)
        return False


def _response_total(response, resume_from: int) -> Optional[int]:
    content_range = response.headers.get("Content-Range", "")
    match = re.search(r"/(\d+)$", content_range)
    if match:
        return int(match.group(1))
    length = response.headers.get("Content-Length")
    if length and length.isdigit():
        return resume_from + int(length)
    return None


def _log_progress(downloaded: int, total: Optional[int], started: float) -> None:
    elapsed = max(time.monotonic() - started, 0.001)
    speed = downloaded / elapsed / (1024 * 1024)
    if total:
        percent = downloaded / total * 100
        LOGGER.info(
            "downloaded %.1f%% (%s / %s bytes, %.1f MB/s)",
            percent,
            f"{downloaded:,}",
            f"{total:,}",
            speed,
        )
    else:
        LOGGER.info("downloaded %s bytes (%.1f MB/s)", f"{downloaded:,}", speed)


def _verify_sha256(path: Path, expected: Optional[str]) -> None:
    """Verify the archive checksum and delete it on a mismatch."""
    if not expected:
        return
    value = expected.strip().lower()
    if value.startswith("sha256:"):
        value = value[len("sha256:") :]
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    actual = digest.hexdigest()
    if actual != value:
        path.unlink(missing_ok=True)
        raise DataArchiveError(f"SHA-256 mismatch: expected {value}, got {actual}")


def _safe_extract_zip(source: Path, destination: Path) -> None:
    """Extract a zip, rejecting members that escape the destination."""
    root = destination.resolve()
    with zipfile.ZipFile(source) as archive:
        for member in archive.infolist():
            target = (destination / member.filename).resolve()
            if not target.is_relative_to(root):
                raise DataArchiveError(f"Unsafe path in zip archive: {member.filename}")
        archive.extractall(destination)


def _safe_extract_tar(source: Path, destination: Path) -> None:
    """Extract a tar with the data filter or an explicit path check."""
    with tarfile.open(source) as archive:
        parameters = inspect.signature(archive.extractall).parameters
        if "filter" in parameters:
            archive.extractall(destination, filter="data")
            return
        root = destination.resolve()
        for member in archive.getmembers():
            target = (destination / member.name).resolve()
            if not target.is_relative_to(root):
                raise DataArchiveError(f"Unsafe path in tar archive: {member.name}")
        archive.extractall(destination)
