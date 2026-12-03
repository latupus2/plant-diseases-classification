// Canvas code lives in its own module so tests can vi.mock it (jsdom has no canvas).

/**
 * Longest side of a history thumbnail, px. Big enough for the result page (up to 260 CSS
 * px) to look sharp, small enough (~15-25 KB as JPEG) for 50 entries in localStorage.
 */
export const THUMBNAIL_SIDE = 320;

/**
 * Downscale an image to a small JPEG data URL for history. createImageBitmap applies
 * the EXIF orientation, and re-encoding through a canvas drops all metadata (EXIF,
 * GPS). Returns null when the browser can't do it; history then shows a placeholder.
 */
export async function makeThumbnail(image: Blob, side = THUMBNAIL_SIDE): Promise<string | null> {
  try {
    const bitmap = await createImageBitmap(image, { imageOrientation: 'from-image' });
    const scale = Math.min(1, side / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(bitmap.width * scale));
    canvas.height = Math.max(1, Math.round(bitmap.height * scale));
    const context = canvas.getContext('2d');
    if (!context) return null;
    context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    bitmap.close();
    return canvas.toDataURL('image/jpeg', 0.7);
  } catch {
    return null;
  }
}
