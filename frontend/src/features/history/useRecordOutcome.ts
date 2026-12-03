import { useEffect } from 'react';
import type { PollingState } from '../prediction/usePredictionPolling';
import { updateHistoryEntry, type HistoryEntry } from './historyStore';

type OutcomePatch = Partial<Omit<HistoryEntry, 'requestId' | 'createdAt'>>;

/** What a polling state means for the history entry; null = leave it as it is. */
export function historyPatchFor(state: PollingState): OutcomePatch | null {
  switch (state.phase) {
    case 'waiting':
      // Also after "Try again" following a timeout: back to processing.
      return { status: 'processing' };
    case 'timed_out':
      return { status: 'timeout' };
    case 'not_found':
      // Expired or unknown on the server: keep whatever history already knows.
      return null;
    case 'done': {
      const { outcome } = state;
      if (outcome.kind === 'completed') {
        return {
          status: 'completed',
          label: outcome.prediction.label,
          confidence: outcome.prediction.confidence,
          isHealthy: outcome.prediction.isHealthy,
        };
      }
      return { status: outcome.kind, label: null, confidence: null, isHealthy: null };
    }
  }
}

/** Keeps the history entry of `requestId` (if there is one) in step with the result page. */
export function useRecordOutcome(requestId: string, state: PollingState): void {
  const patch = historyPatchFor(state);
  const key = patch ? JSON.stringify(patch) : null;
  useEffect(() => {
    if (key) updateHistoryEntry(requestId, JSON.parse(key) as OutcomePatch);
  }, [requestId, key]);
}
