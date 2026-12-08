"""Redis worker service loop."""

from __future__ import annotations

import logging
import threading
import time
from typing import Optional

from PIL import Image

from plant_diseases_classification.inference.predictor import Predictor, load_predictor
from plant_diseases_classification.inference.types import ModelError
from plant_diseases_classification.logging_utils import log_event
from plant_diseases_classification.worker.config import WorkerConfig
from plant_diseases_classification.worker.images import (
    ImageLoadError,
    load_image,
    resolve_image_path,
)
from plant_diseases_classification.worker.jobs import Job, JobError, parse_job
from plant_diseases_classification.worker.queue import JobQueue
from plant_diseases_classification.worker.results import ResultError, build_failure, build_result

WARMUP_SIZE = (256, 256)


class WorkerService:
    """Consume ``q:jobs``, score images and publish results to ``q:results``.

    Handles retries, dead-lettering, heartbeat bookkeeping and graceful shutdown.
    """

    def __init__(
        self,
        config: WorkerConfig,
        *,
        predictor_cfg=None,
        predictor: Optional[Predictor] = None,
        queue: Optional[JobQueue] = None,
        logger: Optional[logging.Logger] = None,
    ) -> None:
        self.config = config
        self.predictor_cfg = predictor_cfg
        self.predictor = predictor
        self.queue = queue if queue is not None else JobQueue(config)
        self.log = logger if logger is not None else logging.getLogger("plant-diseases.worker")
        self._stop = threading.Event()
        self._last_heartbeat = 0.0

    def stop(self) -> None:
        self._stop.set()

    @property
    def stopping(self) -> bool:
        return self._stop.is_set()

    def load_model(self) -> Predictor:
        """Load the predictor once and log its metadata."""
        if self.predictor is not None:
            return self.predictor
        if self.predictor_cfg is None:
            raise RuntimeError("predictor_cfg is required to load the model")
        log_event(
            self.log,
            logging.INFO,
            "loading inference backend",
            backend=str(self.predictor_cfg.inference.backend),
        )
        self.predictor = load_predictor(self.predictor_cfg)
        log_event(self.log, logging.INFO, "inference backend loaded", **self.predictor.info)
        return self.predictor

    def warmup(self) -> None:
        """Run one dummy prediction so the first real request is not cold."""
        if self.predictor is None:
            raise RuntimeError("model is not loaded")
        image = Image.new("RGB", WARMUP_SIZE, (128, 128, 128))
        started = time.perf_counter()
        prediction = self.predictor.predict(image, top_k=self.config.top_k)
        log_event(
            self.log,
            logging.INFO,
            "model warmup finished",
            model_status=prediction.status,
            inference_ms=prediction.inference_ms,
            elapsed_ms=int((time.perf_counter() - started) * 1000),
        )

    def _load_predictor_with_retry(self) -> None:
        deadline = time.monotonic() + self.config.model_load_timeout
        while self.predictor is None:
            try:
                self.load_model()
            except ModelError as exc:
                if time.monotonic() >= deadline:
                    raise
                log_event(
                    self.log,
                    logging.WARNING,
                    "inference backend is not ready; retrying",
                    error=str(exc),
                    timeout_seconds=self.config.model_load_timeout,
                )
                if self._stop.wait(self.config.retry_delay):
                    raise RuntimeError("stopped while waiting for the inference backend") from exc

    def run(self, once: bool = False) -> None:
        """Load the model, recover stale jobs and loop until ``stop`` is called.

        With ``once=True`` a single job is processed before returning.
        """
        self._load_predictor_with_retry()
        self._wait_for_redis()
        try:
            recovered = self.queue.recover_processing()
        except Exception as exc:
            log_event(
                self.log,
                logging.ERROR,
                "failed to recover the processing list",
                error=str(exc),
            )
            recovered = 0
        if recovered:
            log_event(
                self.log,
                logging.WARNING,
                "recovered stale jobs",
                count=recovered,
            )
        self.warmup()
        self._heartbeat()
        log_event(self.log, logging.INFO, "worker started", **self.config.as_log_fields())
        while not self._stop.is_set():
            if time.monotonic() - self._last_heartbeat >= self.config.heartbeat_interval:
                self._heartbeat()
            try:
                raw = self.queue.claim()
            except Exception as exc:
                log_event(self.log, logging.ERROR, "queue claim failed", error=str(exc))
                self._stop.wait(min(max(self.config.retry_delay, 1.0), 5.0))
                continue
            if raw is None:
                continue
            try:
                self.handle_raw(raw)
            except Exception:
                self.log.exception(
                    "job handling crashed",
                    extra={"fields": {"request_id": _request_id_hint(raw)}},
                )
                try:
                    self.queue.requeue(raw)
                except Exception as exc:
                    log_event(
                        self.log,
                        logging.ERROR,
                        "failed to requeue job after crash",
                        error=str(exc),
                    )
            if once:
                break
        log_event(self.log, logging.INFO, "worker stopped")

    def handle_raw(self, raw: str) -> None:
        """Validate one raw message, skip finished requests and process the job."""
        try:
            job = parse_job(raw)
        except JobError as exc:
            log_event(
                self.log,
                logging.WARNING,
                "dropping invalid job",
                error=str(exc),
                raw=raw[:512],
            )
            try:
                self.queue.dead_letter(raw, f"invalid job: {exc}")
                self.queue.ack(raw)
            except Exception as queue_exc:
                log_event(
                    self.log,
                    logging.ERROR,
                    "failed to dead-letter invalid job",
                    error=str(queue_exc),
                )
            return
        try:
            status = self.queue.report_status(job.request_id)
        except Exception as exc:
            log_event(
                self.log,
                logging.ERROR,
                "cannot read backend status; requeueing job",
                request_id=job.request_id,
                error=str(exc),
            )
            try:
                self.queue.requeue(job.raw)
            except Exception as queue_exc:
                log_event(
                    self.log,
                    logging.ERROR,
                    "failed to requeue job",
                    request_id=job.request_id,
                    error=str(queue_exc),
                )
            return
        if status is None:
            log_event(
                self.log,
                logging.WARNING,
                "dropping job for expired or unknown request",
                request_id=job.request_id,
            )
            self.queue.ack(job.raw)
            return
        if status != "processing":
            log_event(
                self.log,
                logging.INFO,
                "dropping job whose request is already finished",
                request_id=job.request_id,
                backend_status=status,
            )
            self.queue.ack(job.raw)
            self.queue.clear_attempts(job.request_id)
            return
        self.process_job(job)

    def process_job(self, job: Job) -> None:
        """Load the image, run the predictor and publish the result or failure."""
        started = time.perf_counter()
        try:
            path = resolve_image_path(job.path, upload_dir=self.config.upload_dir)
            image = load_image(path)
            prediction = self.predictor.predict(image, top_k=self.config.top_k)
        except (ImageLoadError, ModelError) as exc:
            self._handle_failure(job, exc, started)
            return
        except Exception as exc:
            self._handle_failure(job, f"unexpected error: {exc}", started)
            return
        try:
            message = build_result(
                job,
                prediction,
                model_name=self.predictor.model_name,
                model_version=self.predictor.model_version,
            )
        except ResultError as exc:
            self._handle_failure(job, f"invalid prediction: {exc}", started)
            return
        try:
            self.queue.publish_result(message)
        except Exception as exc:
            self._handle_failure(job, f"failed to publish result: {exc}", started)
            return
        try:
            self.queue.ack(job.raw)
            self.queue.clear_attempts(job.request_id)
        except Exception as exc:
            log_event(
                self.log,
                logging.WARNING,
                "result published but ack failed",
                request_id=job.request_id,
                error=str(exc),
            )
        log_event(
            self.log,
            logging.INFO,
            "job completed",
            request_id=job.request_id,
            model_status=prediction.status,
            backend_status=message["status"],
            label=prediction.label or None,
            confidence=round(float(prediction.confidence), 6),
            inference_ms=prediction.inference_ms,
            total_ms=int((time.perf_counter() - started) * 1000),
            warnings=prediction.warnings or None,
        )

    def _handle_failure(self, job: Job, error: object, started: float) -> None:
        """Retry until ``max_attempts``, then publish a failure and dead-letter it."""
        inference_ms = int((time.perf_counter() - started) * 1000)
        error_text = str(error)
        try:
            attempts = self.queue.increment_attempts(job.request_id)
        except Exception as exc:
            log_event(
                self.log,
                logging.ERROR,
                "cannot record attempt; job left in processing list",
                request_id=job.request_id,
                error=str(exc),
            )
            return
        if attempts < self.config.max_attempts:
            log_event(
                self.log,
                logging.WARNING,
                "job failed; scheduling retry",
                request_id=job.request_id,
                attempt=attempts,
                max_attempts=self.config.max_attempts,
                error=error_text,
            )
            try:
                self.queue.requeue(job.raw)
            except Exception as exc:
                log_event(
                    self.log,
                    logging.ERROR,
                    "failed to requeue job for retry",
                    request_id=job.request_id,
                    error=str(exc),
                )
                return
            self._stop.wait(self.config.retry_delay)
            return
        message = build_failure(
            job,
            error_text,
            model_name=self.predictor.model_name if self.predictor else None,
            model_version=self.predictor.model_version if self.predictor else None,
            inference_ms=inference_ms,
        )
        try:
            self.queue.publish_result(message)
            self.queue.dead_letter(job.raw, error_text)
            self.queue.ack(job.raw)
            self.queue.clear_attempts(job.request_id)
        except Exception as exc:
            log_event(
                self.log,
                logging.ERROR,
                "failed to publish failure result; job left for recovery",
                request_id=job.request_id,
                error=str(exc),
            )
            return
        log_event(
            self.log,
            logging.ERROR,
            "job failed permanently",
            request_id=job.request_id,
            attempts=attempts,
            error=error_text,
            inference_ms=inference_ms,
        )

    def _wait_for_redis(self, timeout: float = 30.0) -> None:
        """Poll Redis until it responds or the timeout expires."""
        deadline = time.monotonic() + timeout
        while True:
            try:
                self.queue.ping()
                return
            except Exception as exc:
                if time.monotonic() >= deadline:
                    raise
                log_event(
                    self.log,
                    logging.WARNING,
                    "redis is not ready; retrying",
                    error=str(exc),
                )
                if self._stop.wait(2.0):
                    raise RuntimeError("stopped while waiting for Redis")

    def _heartbeat(self) -> None:
        """Publish the worker heartbeat, logging failures without stopping."""
        try:
            self.queue.heartbeat(
                model=self.predictor.model_name if self.predictor else None,
                model_version=self.predictor.model_version if self.predictor else None,
                queue_jobs=self.config.queue_jobs,
                queue_results=self.config.queue_results,
            )
            self._last_heartbeat = time.monotonic()
        except Exception as exc:
            log_event(self.log, logging.WARNING, "heartbeat failed", error=str(exc))


def _request_id_hint(raw: str) -> Optional[str]:
    try:
        return parse_job(raw).request_id
    except JobError:
        return None
