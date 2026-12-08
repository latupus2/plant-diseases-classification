// Browser image decoding. Kept in its own module so tests can vi.mock it (jsdom can't decode).

export interface LoadedImage {
  /** Object URL of the original file; the caller revokes it. */
  url: string;
  /** Natural size after the browser applied EXIF orientation. */
  width: number;
  height: number;
}

export const ACCEPTED_TYPES = ['image/jpeg', 'image/png', 'image/webp'] as const;
const ACCEPTED_EXTENSIONS = /\.(jpe?g|png|webp)$/i;

export class ImageLoadError extends Error {}

/** MIME first; some platforms send an empty type, so fall back to the extension. */
export function isAcceptedImageFile(file: File): boolean {
  if (file.type) return (ACCEPTED_TYPES as readonly string[]).includes(file.type);
  return ACCEPTED_EXTENSIONS.test(file.name);
}

/** Decode a file into an object URL plus its EXIF-oriented size. */
export async function loadImage(file: File): Promise<LoadedImage> {
  const url = URL.createObjectURL(file);
  const image = new Image();
  image.src = url;
  try {
    await image.decode();
  } catch {
    URL.revokeObjectURL(url);
    throw new ImageLoadError('This file could not be opened as an image.');
  }
  return { url, width: image.naturalWidth, height: image.naturalHeight };
}
