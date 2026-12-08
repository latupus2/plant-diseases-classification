/** Parse a positive integer env value, or return the fallback. */
function positiveInt(value: string | undefined, fallback: number): number {
  const parsed = Number.parseInt(value ?? '', 10);
  return Number.isInteger(parsed) && parsed > 0 ? parsed : fallback;
}

/** Build-time settings (Vite inlines import.meta.env at build). */
export const appConfig = {
  pollIntervalMs: positiveInt(import.meta.env.VITE_POLL_INTERVAL_MS, 1000),
  pollTimeoutMs: positiveInt(import.meta.env.VITE_POLL_TIMEOUT_MS, 60_000),
  apiMocking: import.meta.env.DEV && import.meta.env.VITE_API_MOCKING === 'true',
} as const;
