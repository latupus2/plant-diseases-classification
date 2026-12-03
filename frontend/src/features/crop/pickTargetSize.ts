/**
 * Largest allowed side that is ≤ the crop side, so we only ever downscale.
 * Returns null when the crop is smaller than every allowed size.
 * `allowedSizes` must be ascending (as ModelSummary.allowedSizes is).
 */
export function pickTargetSize(cropSide: number, allowedSizes: readonly number[]): number | null {
  let best: number | null = null;
  for (const size of allowedSizes) {
    if (size <= cropSide) best = size;
  }
  return best;
}

/**
 * How far the user may zoom in so the crop never gets smaller than the smallest allowed size.
 * At zoom z the square crop side is `shortSide / z`.
 */
export function maxZoomFor(shortSide: number, allowedSizes: readonly number[]): number {
  const smallest = allowedSizes[0];
  if (!smallest || shortSide <= smallest) return 1;
  return shortSide / smallest;
}
