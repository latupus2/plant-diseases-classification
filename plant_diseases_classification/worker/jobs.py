"""Parsing and validation of backend ``q:jobs`` messages."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Mapping, Optional

UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
SUPPORTED_FORMATS = {"jpg", "jpeg"}


class JobError(ValueError):
    """Raised when a queue message is not a valid job."""


@dataclass(frozen=True)
class Job:
    """A validated ``q:jobs`` message passed to the worker."""

    request_id: str
    path: str
    format: str
    width: Optional[int]
    height: Optional[int]
    created_at: Optional[str]
    raw: str = ""

    @classmethod
    def from_message(cls, message: Mapping[str, Any], raw: str = "") -> "Job":
        """Validate a decoded message and build a :class:`Job`."""
        request_id = message.get("request_id")
        if not isinstance(request_id, str) or not UUID_RE.match(request_id):
            raise JobError("missing or invalid request_id")
        path = message.get("path")
        if not isinstance(path, str) or not path.strip():
            raise JobError("missing or invalid path")
        image_format = str(message.get("format", "jpg")).strip().lower()
        if image_format not in SUPPORTED_FORMATS:
            raise JobError(f"unsupported format: {image_format!r}")
        width = _optional_positive_int(message.get("width"), "width")
        height = _optional_positive_int(message.get("height"), "height")
        created_at = message.get("created_at")
        if created_at is not None and not isinstance(created_at, str):
            raise JobError("created_at must be a string")
        return cls(
            request_id=request_id,
            path=path,
            format=image_format,
            width=width,
            height=height,
            created_at=created_at,
            raw=raw,
        )


def _optional_positive_int(value: Any, field: str) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise JobError(f"{field} must be a positive integer")
    return value


def parse_job(raw: str) -> Job:
    """Parse a raw Redis message into a :class:`Job` or raise :class:`JobError`."""
    try:
        data = json.loads(raw)
    except (TypeError, json.JSONDecodeError) as exc:
        raise JobError(f"invalid json: {exc}") from exc
    if not isinstance(data, dict):
        raise JobError("job must be a JSON object")
    return Job.from_message(data, raw=raw)
