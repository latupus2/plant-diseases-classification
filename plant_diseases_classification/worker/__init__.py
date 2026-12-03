"""Redis worker that consumes backend jobs and calls Triton."""

from plant_diseases_classification.worker.service import WorkerService

__all__ = ["WorkerService"]
