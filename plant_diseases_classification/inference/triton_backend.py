"""Triton HTTP inference backend."""

from __future__ import annotations

import logging
from typing import Tuple

import numpy as np

from plant_diseases_classification.inference.types import ModelError

LOGGER = logging.getLogger(__name__)


class TritonBackend:
    """Triton HTTP client exposing the same two-head interface as ONNX."""

    def __init__(
        self,
        *,
        url: str,
        model_name: str,
        model_version: str,
        input_name: str,
        crop_output: str,
        condition_output: str,
        timeout: float = 30.0,
    ) -> None:
        try:
            import tritonclient.http as httpclient
        except ImportError as exc:
            raise ModelError("tritonclient[http] is required for the Triton backend") from exc
        self._httpclient = httpclient
        self.url = str(url)
        self.model_name = str(model_name)
        self.model_version = str(model_version)
        self.input_name = str(input_name)
        self.crop_output = str(crop_output)
        self.condition_output = str(condition_output)
        self.timeout = float(timeout)
        self.client = httpclient.InferenceServerClient(
            url=self.url,
            connection_timeout=self.timeout,
            network_timeout=self.timeout,
        )
        self._check_ready()

    def _check_ready(self) -> None:
        """Fail early if the server or the configured model version is not ready."""
        try:
            if not self.client.is_server_live():
                raise ModelError(f"Triton server is not live at {self.url}")
            if not self.client.is_model_ready(self.model_name, self.model_version):
                raise ModelError(
                    f"Triton model {self.model_name!r} version {self.model_version!r} is not ready"
                )
        except ModelError:
            raise
        except Exception as exc:
            raise ModelError(f"could not connect to Triton at {self.url}: {exc}") from exc

    def infer(self, batch: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """Run one batch and return crop/condition logits for its first row."""
        try:
            tensor = np.ascontiguousarray(batch, dtype=np.float32)
            infer_input = self._httpclient.InferInput(self.input_name, list(tensor.shape), "FP32")
            infer_input.set_data_from_numpy(tensor)
            outputs = [
                self._httpclient.InferRequestedOutput(self.crop_output),
                self._httpclient.InferRequestedOutput(self.condition_output),
            ]
            response = self.client.infer(
                model_name=self.model_name,
                inputs=[infer_input],
                model_version=self.model_version,
                outputs=outputs,
                timeout=int(self.timeout * 1_000_000),
            )
            crop_logits = np.asarray(response.as_numpy(self.crop_output), dtype=np.float32)
            condition_logits = np.asarray(
                response.as_numpy(self.condition_output), dtype=np.float32
            )
        except Exception as exc:
            raise ModelError(f"Triton inference failed: {exc}") from exc
        if crop_logits.shape[0] != tensor.shape[0] or condition_logits.shape[0] != tensor.shape[0]:
            raise ModelError("Triton returned a batch with an unexpected number of rows")
        return crop_logits[0], condition_logits[0]

    def close(self) -> None:
        try:
            self.client.close()
        except Exception:
            LOGGER.debug("failed to close the Triton client", exc_info=True)
