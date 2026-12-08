"""Worker settings loaded from the Hydra ``worker`` config group."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from omegaconf import DictConfig


@dataclass(frozen=True)
class WorkerConfig:
    """Redis, queue, retry and heartbeat settings for the serving worker."""

    redis_url: str = "redis://localhost:6379/0"
    queue_jobs: str = "q:jobs"
    queue_results: str = "q:results"
    queue_processing: str = "q:jobs:processing"
    queue_dead_letter: str = "q:jobs:dead"
    attempts_key: str = "worker:attempts"
    recovery_lock_key: str = "worker:recovery"
    heartbeat_key: str = "worker:heartbeat"
    upload_dir: Optional[Path] = None
    poll_timeout: float = 1.0
    max_attempts: int = 3
    retry_delay: float = 1.0
    heartbeat_interval: float = 10.0
    heartbeat_ttl: int = 30
    model_load_timeout: float = 180.0
    socket_timeout: float = 10.0
    log_level: str = "INFO"
    log_json: bool = True
    top_k: int = 3

    @classmethod
    def from_config(cls, cfg: DictConfig) -> "WorkerConfig":
        """Build and validate the settings from the Hydra ``worker`` group."""
        upload_dir = cfg.get("upload_dir")
        settings = cls(
            redis_url=str(cfg.redis_url),
            queue_jobs=str(cfg.queue_jobs),
            queue_results=str(cfg.queue_results),
            queue_processing=str(cfg.queue_processing),
            queue_dead_letter=str(cfg.queue_dead_letter),
            attempts_key=str(cfg.attempts_key),
            recovery_lock_key=str(cfg.recovery_lock_key),
            heartbeat_key=str(cfg.heartbeat_key),
            upload_dir=Path(str(upload_dir)).expanduser() if upload_dir else None,
            poll_timeout=float(cfg.poll_timeout),
            max_attempts=int(cfg.max_attempts),
            retry_delay=float(cfg.retry_delay),
            heartbeat_interval=float(cfg.heartbeat_interval),
            heartbeat_ttl=int(cfg.heartbeat_ttl),
            model_load_timeout=float(cfg.model_load_timeout),
            socket_timeout=float(cfg.socket_timeout),
            log_level=str(cfg.log_level),
            log_json=bool(cfg.log_json),
            top_k=int(cfg.top_k),
        )
        settings.validate()
        return settings

    def validate(self) -> None:
        """Raise ``ValueError`` if a setting is out of its valid range."""
        if not self.redis_url:
            raise ValueError("worker.redis_url must not be empty")
        if self.top_k < 1:
            raise ValueError("worker.top_k must be >= 1")
        if self.max_attempts < 1:
            raise ValueError("worker.max_attempts must be >= 1")
        if self.poll_timeout <= 0:
            raise ValueError("worker.poll_timeout must be > 0")
        if self.retry_delay < 0:
            raise ValueError("worker.retry_delay must be >= 0")
        if self.heartbeat_interval <= 0:
            raise ValueError("worker.heartbeat_interval must be > 0")
        if self.heartbeat_ttl <= self.heartbeat_interval:
            raise ValueError("worker.heartbeat_ttl must be greater than heartbeat_interval")
        if self.model_load_timeout <= 0:
            raise ValueError("worker.model_load_timeout must be > 0")

    def as_log_fields(self) -> dict[str, Any]:
        """Return the queue settings useful in structured log records."""
        return {
            "redis_url": self.redis_url,
            "queue_jobs": self.queue_jobs,
            "queue_results": self.queue_results,
            "queue_processing": self.queue_processing,
        }
