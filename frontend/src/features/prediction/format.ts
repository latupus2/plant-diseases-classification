/** 0.924 → "92%". Always a whole percent. */
export function formatPercent(confidence: number): string {
  const clamped = Math.min(1, Math.max(0, confidence));
  return `${Math.round(clamped * 100)}%`;
}
