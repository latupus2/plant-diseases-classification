import { isApiError, NETWORK_ERROR_STATUS } from '../../api/client';

/** User-facing text for a failed backend call. */
export function describeError(error: unknown): string {
  if (isApiError(error)) {
    if (error.status === NETWORK_ERROR_STATUS) {
      return "Can't reach the server. Check your connection and try again.";
    }
    if (error.status === 503) return 'The service is busy right now. Try again later.';
    if (error.status >= 500) return 'Something went wrong on the server. Try again later.';
    // 4xx: ld-srv explains what's wrong with the upload in plain text.
    return `The photo was rejected: ${error.message}`;
  }
  return error instanceof Error ? error.message : 'Something went wrong. Try again.';
}
