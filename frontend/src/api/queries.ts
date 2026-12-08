import { queryOptions, useMutation, useQuery } from '@tanstack/react-query';
import { isApiError } from './client';
import { fetchClassCatalog, fetchModelSummary } from './meta';
import { fetchPredictionOutcome, submitPrediction } from './predictions';

export const queryKeys = {
  model: ['model'] as const,
  classes: ['classes'] as const,
  prediction: (requestId: string) => ['prediction', requestId] as const,
};

/** Model info and the class catalog change only with a backend deploy: fetch once. */
export const modelQuery = queryOptions({
  queryKey: queryKeys.model,
  queryFn: ({ signal }) => fetchModelSummary(signal),
  staleTime: Infinity,
});

export const classesQuery = queryOptions({
  queryKey: queryKeys.classes,
  queryFn: ({ signal }) => fetchClassCatalog(signal),
  staleTime: Infinity,
});

/** Query hook for the model summary (cached forever). */
export function useModelSummary() {
  return useQuery(modelQuery);
}

/** Query hook for the class catalog (cached forever). */
export function useClassCatalog() {
  return useQuery(classesQuery);
}

/** Query options for one prediction; polling is added by the caller. */
export function predictionQuery(requestId: string) {
  return queryOptions({
    queryKey: queryKeys.prediction(requestId),
    queryFn: ({ signal }) => fetchPredictionOutcome(requestId, signal),
    // A 404 is final (unknown or expired id); other errors are retried by polling.
    retry: false,
    staleTime: 0,
  });
}

/**
 * Polls GET /predictions/:id every `intervalMs` while the report is processing.
 * `active` = false stops polling (used for the client-side timeout).
 */
export function usePredictionOutcome(requestId: string, intervalMs: number, active: boolean) {
  return useQuery({
    ...predictionQuery(requestId),
    refetchInterval: (query) => {
      if (!active) return false;
      const { data, error } = query.state;
      if (isApiError(error) && error.isNotFound) return false;
      if (data && data.kind !== 'processing') return false;
      return intervalMs;
    },
    refetchIntervalInBackground: true,
  });
}

/** Mutation hook that uploads one prepared image. */
export function useSubmitPrediction() {
  return useMutation({ mutationFn: (image: Blob) => submitPrediction(image) });
}
