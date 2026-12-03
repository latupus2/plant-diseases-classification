import { describe, expect, it } from 'vitest';
import { historyPatchFor } from './useRecordOutcome';

describe('historyPatchFor', () => {
  it('maps waiting and timeout', () => {
    expect(historyPatchFor({ phase: 'waiting', connectionProblem: false })).toEqual({
      status: 'processing',
    });
    expect(historyPatchFor({ phase: 'timed_out' })).toEqual({ status: 'timeout' });
  });

  it('leaves the entry alone on 404', () => {
    expect(historyPatchFor({ phase: 'not_found' })).toBeNull();
  });

  it('stores the top label for a completed result', () => {
    expect(
      historyPatchFor({
        phase: 'done',
        outcome: {
          kind: 'completed',
          requestId: 'a',
          model: null,
          prediction: {
            label: 'tomato___healthy',
            cropId: 'tomato',
            cropConfidence: 0.98,
            conditionId: 'healthy',
            conditionConfidence: 0.97,
            isHealthy: true,
            confidence: 0.95,
          },
          topK: [],
          inferenceMs: 1,
        },
      }),
    ).toEqual({
      status: 'completed',
      label: 'tomato___healthy',
      confidence: 0.95,
      isHealthy: true,
    });
  });

  it.each(['unsupported', 'failed', 'unknown'] as const)('maps %s without a label', (kind) => {
    const outcome =
      kind === 'unsupported'
        ? { kind, requestId: 'a', model: null, topK: [], message: null }
        : kind === 'failed'
          ? { kind, requestId: 'a', message: 'x' }
          : { kind, requestId: 'a', status: 'weird' };
    expect(historyPatchFor({ phase: 'done', outcome })).toEqual({
      status: kind,
      label: null,
      confidence: null,
      isHealthy: null,
    });
  });
});
