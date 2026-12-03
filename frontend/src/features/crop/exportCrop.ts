// Canvas work for the upload. Kept in its own module so tests can vi.mock it (jsdom has no canvas).

export interface PixelArea {
  x: number;
  y: number;
  width: number;
  height: number;
}

export const JPEG_QUALITY = 0.9;

function createCanvas(width: number, height: number): HTMLCanvasElement {
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  return canvas;
}

function context2d(canvas: HTMLCanvasElement): CanvasRenderingContext2D {
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('Canvas is not supported in this browser.');
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = 'high';
  return ctx;
}

/**
 * Cuts `area` (in natural image pixels) out of the image at `imageUrl`, scales it to
 * `size`×`size` and encodes it as JPEG. Large reductions are done in halving steps,
 * which looks noticeably sharper than one big drawImage.
 * The browser applies EXIF orientation when decoding, matching what the cropper showed.
 */
export async function exportCrop(imageUrl: string, area: PixelArea, size: number): Promise<Blob> {
  const image = new Image();
  image.src = imageUrl;
  await image.decode();

  let side = Math.round(Math.min(area.width, area.height));
  let source: CanvasImageSource = image;
  let sx = Math.round(area.x);
  let sy = Math.round(area.y);

  while (side / 2 >= size) {
    const half = Math.floor(side / 2);
    const step = createCanvas(half, half);
    context2d(step).drawImage(source, sx, sy, side, side, 0, 0, half, half);
    source = step;
    sx = 0;
    sy = 0;
    side = half;
  }

  const output = createCanvas(size, size);
  context2d(output).drawImage(source, sx, sy, side, side, 0, 0, size, size);

  return new Promise<Blob>((resolve, reject) => {
    output.toBlob(
      (blob) => (blob ? resolve(blob) : reject(new Error('Could not encode the image.'))),
      'image/jpeg',
      JPEG_QUALITY,
    );
  });
}
