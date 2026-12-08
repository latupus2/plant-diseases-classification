"""Filesystem helpers shared by the ML and worker code."""

from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def ensure_directory(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def as_path(value: str | Path) -> Path:
    return Path(value).expanduser().resolve()


def relative_to_project(path: str | Path) -> Path:
    """Resolve a relative path against the project root; keep absolute paths."""
    candidate = Path(path)
    if candidate.is_absolute():
        return candidate
    return (PROJECT_ROOT / candidate).resolve()
