import type { ErrorBody } from './types';

/** HTTP status used for failures where no response arrived (offline, DNS, CORS…). */
export const NETWORK_ERROR_STATUS = 0;

/** Every failed backend call rejects with this, so the UI never parses responses itself. */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }

  get isNotFound(): boolean {
    return this.status === 404;
  }

  get isUnavailable(): boolean {
    return this.status === 503 || this.status === NETWORK_ERROR_STATUS;
  }
}

/** Narrow an unknown thrown value to :class:`ApiError`. */
export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError;
}

function isErrorBody(value: unknown): value is ErrorBody {
  return (
    typeof value === 'object' &&
    value !== null &&
    typeof (value as { error?: unknown }).error === 'string'
  );
}

async function readErrorMessage(response: Response): Promise<string> {
  try {
    const body: unknown = await response.json();
    if (isErrorBody(body)) return body.error;
  } catch {
    // Not JSON (e.g. an nginx error page): fall through to the generic text.
  }
  return `Request failed with status ${response.status}`;
}

/** fetch + JSON for ld-srv. Paths are relative (`/api/v1/...`), never a full host. */
export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      ...init,
      headers: { Accept: 'application/json', ...init?.headers },
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error;
    throw new ApiError(NETWORK_ERROR_STATUS, 'Cannot reach the server');
  }

  if (!response.ok) {
    throw new ApiError(response.status, await readErrorMessage(response));
  }
  return (await response.json()) as T;
}
