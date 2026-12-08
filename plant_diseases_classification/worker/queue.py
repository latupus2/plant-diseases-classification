"""Redis queue primitives with at-least-once delivery."""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import redis

from plant_diseases_classification.worker.config import WorkerConfig


class QueueError(RuntimeError):
    """Raised when a queue operation cannot be completed."""


class JobQueue:
    """Redis queues with at-least-once delivery through a processing list."""

    def __init__(self, config: WorkerConfig, client: Optional[redis.Redis] = None):
        self.config = config
        self._client = client
        self._owns_client = client is None

    @property
    def client(self) -> redis.Redis:
        """Lazily create the Redis client on first use."""
        if self._client is None:
            self._client = redis.Redis.from_url(
                self.config.redis_url,
                decode_responses=True,
                protocol=2,
                socket_timeout=self.config.socket_timeout,
                socket_connect_timeout=self.config.socket_timeout,
                health_check_interval=30,
            )
        return self._client

    def close(self) -> None:
        if self._owns_client and self._client is not None:
            try:
                self._client.close()
            finally:
                self._client = None

    def ping(self) -> bool:
        return bool(self.client.ping())

    def claim(self, timeout: Optional[float] = None) -> Optional[str]:
        """Atomically move one job from ``q:jobs`` to ``q:jobs:processing``."""
        raw = self.client.blmove(
            self.config.queue_jobs,
            self.config.queue_processing,
            timeout=self.config.poll_timeout if timeout is None else timeout,
            src="LEFT",
            dest="RIGHT",
        )
        return raw if isinstance(raw, str) else None

    def ack(self, raw: str) -> None:
        """Remove a finished job from the processing list."""
        self.client.lrem(self.config.queue_processing, 1, raw)

    def requeue(self, raw: str) -> None:
        """Return a failed job to the front of the jobs queue."""
        self.client.lpush(self.config.queue_jobs, raw)
        self.client.lrem(self.config.queue_processing, 1, raw)

    def recover_processing(self) -> int:
        """Requeue jobs left in processing by a crash; returns how many moved."""
        lock_acquired = self.client.set(
            self.config.recovery_lock_key,
            f"{os.getpid()}:{time.time()}",
            nx=True,
            ex=120,
        )
        if not lock_acquired:
            return 0
        recovered = 0
        try:
            while True:
                raw = self.client.rpop(self.config.queue_processing)
                if raw is None:
                    break
                if self._status_from_raw(raw) == "processing":
                    self.client.lpush(self.config.queue_jobs, raw)
                    recovered += 1
        finally:
            try:
                self.client.delete(self.config.recovery_lock_key)
            except Exception:
                pass
        return recovered

    def publish_result(self, message: Dict[str, Any]) -> None:
        """Push a result message onto ``q:results``."""
        payload = json.dumps(message, ensure_ascii=False, separators=(",", ":"))
        self.client.lpush(self.config.queue_results, payload)

    def dead_letter(self, raw: str, reason: str) -> None:
        """Store an unprocessable job with a reason in the dead-letter list."""
        payload = json.dumps(
            {
                "reason": str(reason),
                "received_at": datetime.now(timezone.utc).isoformat(),
                "raw": raw,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        self.client.lpush(self.config.queue_dead_letter, payload)

    def heartbeat(self, **extra: Any) -> None:
        """Write a short-lived worker heartbeat key with optional extra fields."""
        payload: Dict[str, Any] = {
            "pid": os.getpid(),
            "ts": datetime.now(timezone.utc).isoformat(),
        }
        payload.update(extra)
        self.client.set(
            self.config.heartbeat_key,
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            ex=self.config.heartbeat_ttl,
        )

    def attempts(self, request_id: str) -> int:
        """Return how many times ``request_id`` has been attempted."""
        raw = self.client.hget(self.config.attempts_key, request_id)
        try:
            return int(raw) if raw is not None else 0
        except (TypeError, ValueError):
            return 0

    def increment_attempts(self, request_id: str) -> int:
        """Increment and return the attempt counter, expiring it after 24 h."""
        value = int(self.client.hincrby(self.config.attempts_key, request_id, 1))
        self.client.expire(self.config.attempts_key, 24 * 3600)
        return value

    def clear_attempts(self, request_id: str) -> None:
        """Drop the attempt counter for a finished request."""
        self.client.hdel(self.config.attempts_key, request_id)

    def report_status(self, request_id: str) -> Optional[str]:
        """Read the cached report status for ``request_id``, if any."""
        raw = self.client.get(f"pred:{request_id}")
        if raw is None:
            return None
        try:
            data = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            return "unknown"
        if isinstance(data, dict):
            status = data.get("status")
            return status if isinstance(status, str) else "unknown"
        return "unknown"

    def _status_from_raw(self, raw: str) -> Optional[str]:
        try:
            data = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            return None
        if not isinstance(data, dict):
            return None
        request_id = data.get("request_id")
        if not isinstance(request_id, str):
            return None
        try:
            return self.report_status(request_id)
        except Exception:
            return "processing"
