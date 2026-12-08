import { apiRequest } from './client';
import type { PredictionOutcome, ScoredLabel } from './models';
import type { ClassScore, PredictionAccepted, PredictionReport } from './types';

const toScores = (scores: ClassScore[] | undefined): ScoredLabel[] =>
  (scores ?? []).map(({ label, confidence }) => ({ label, confidence }));

/** Map any ld-srv report status to a discriminated UI outcome. */
export function toPredictionOutcome(dto: PredictionReport): PredictionOutcome {
  const requestId = dto.request_id;
  switch (dto.status) {
    case 'processing':
      return { kind: 'processing', requestId };
    case 'completed':
      return {
        kind: 'completed',
        requestId,
        model: dto.model,
        prediction: {
          label: dto.prediction.label,
          cropId: dto.prediction.crop.id,
          cropConfidence: dto.prediction.crop.confidence,
          conditionId: dto.prediction.condition.id,
          conditionConfidence: dto.prediction.condition.confidence,
          isHealthy: dto.prediction.condition.is_healthy,
          confidence: dto.prediction.confidence,
        },
        topK: toScores(dto.top_k),
        inferenceMs: dto.inference_ms,
      };
    case 'unsupported':
      return {
        kind: 'unsupported',
        requestId,
        model: dto.model,
        topK: toScores(dto.top_k),
        message: dto.error,
      };
    case 'failed':
      return { kind: 'failed', requestId, message: dto.error };
    default:
      return { kind: 'unknown', requestId, status: String((dto as { status?: unknown }).status) };
  }
}

/** POST the prepared JPEG. Resolves with the request id to poll. */
export async function submitPrediction(image: Blob, signal?: AbortSignal): Promise<string> {
  const form = new FormData();
  form.append('file', image, 'leaf.jpg');
  const accepted = await apiRequest<PredictionAccepted>('/api/v1/predictions', {
    method: 'POST',
    body: form,
    signal,
  });
  return accepted.request_id;
}

/** Fetch the current report and map it to a UI outcome. */
export async function fetchPredictionOutcome(
  requestId: string,
  signal?: AbortSignal,
): Promise<PredictionOutcome> {
  const report = await apiRequest<PredictionReport>(
    `/api/v1/predictions/${encodeURIComponent(requestId)}`,
    { signal },
  );
  return toPredictionOutcome(report);
}
