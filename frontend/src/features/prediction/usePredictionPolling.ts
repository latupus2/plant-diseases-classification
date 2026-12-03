import { useEffect, useState } from 'react';
import { isApiError } from '../../api/client';
import type { PredictionOutcome } from '../../api/models';
import { usePredictionOutcome } from '../../api/queries';
import { appConfig } from '../../config';

export type PollingState =
  | { phase: 'waiting'; connectionProblem: boolean }
  | { phase: 'done'; outcome: Exclude<PredictionOutcome, { kind: 'processing' }> }
  | { phase: 'not_found' }
  | { phase: 'timed_out' };

/**
 * Polls a prediction until it leaves "processing", returns 404, or the client-side
 * timeout passes (ld-srv has no server-side timeout). Errors other than 404 (503,
 * network) don't stop polling; they only flag a connection problem.
 */
export function usePredictionPolling(requestId: string): {
  state: PollingState;
  /** After a timeout: start polling again with a fresh timeout. */
  retry: () => void;
} {
  const [timedOut, setTimedOut] = useState(false);
  const query = usePredictionOutcome(requestId, appConfig.pollIntervalMs, !timedOut);

  const notFound = isApiError(query.error) && query.error.isNotFound;
  const outcome = query.data;
  const settled = notFound || (outcome !== undefined && outcome.kind !== 'processing');

  useEffect(() => {
    if (settled || timedOut) return;
    const timer = setTimeout(() => setTimedOut(true), appConfig.pollTimeoutMs);
    return () => clearTimeout(timer);
  }, [settled, timedOut]);

  const retry = () => {
    setTimedOut(false);
    void query.refetch();
  };

  let state: PollingState;
  if (notFound) state = { phase: 'not_found' };
  else if (outcome && outcome.kind !== 'processing') state = { phase: 'done', outcome };
  else if (timedOut) state = { phase: 'timed_out' };
  else state = { phase: 'waiting', connectionProblem: query.isError };

  return { state, retry };
}
