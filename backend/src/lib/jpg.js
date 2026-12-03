'use strict';

/**
 * Лёгкий валидатор/парсер JPEG без внешних зависимостей.
 * Проверяет сигнатуру (FFD8) и находит маркер SOF, в котором
 * хранятся реальные размеры изображения (ширина/высота).
 */

class JpegError extends Error {
  constructor(message) {
    super(message);
    this.name = 'JpegError';
  }
}

// SOF0..SOF15, кроме DHT (C4), JPG (C8) и DAC (CC)
const SOF_MARKERS = new Set([
  0xc0, 0xc1, 0xc2, 0xc3, 0xc5, 0xc6, 0xc7, 0xc9, 0xca, 0xcb, 0xcd, 0xce, 0xcf,
]);

/**
 * Возвращает { width, height } или бросает JpegError.
 * @param {Buffer} buffer
 * @returns {{ width: number, height: number }}
 */
function parseJpegDimensions(buffer) {
  if (!Buffer.isBuffer(buffer) || buffer.length < 2) {
    throw new JpegError('file is empty');
  }
  if (buffer[0] !== 0xff || buffer[1] !== 0xd8) {
    throw new JpegError('not a jpeg file');
  }

  const end = buffer.length;
  let i = 2;

  while (i + 2 <= end) {
    if (buffer[i] !== 0xff) {
      throw new JpegError('corrupted: expected marker');
    }
    // "fill bytes" — последовательность FF перед маркером
    while (i + 1 < end && buffer[i + 1] === 0xff) {
      i += 1;
    }
    const marker = buffer[i + 1];

    // Маркеры без payload
    if (
      marker === 0xd8 ||
      marker === 0xd9 ||
      marker === 0xda ||
      marker === 0x00 ||
      (marker >= 0xd0 && marker <= 0xd7)
    ) {
      i += 2;
      if (marker === 0xd9) break; // EOI
      continue;
    }

    if (i + 4 > end) {
      throw new JpegError('corrupted: truncated marker');
    }
    const length = buffer.readUInt16BE(i + 2);
    if (length < 2) {
      throw new JpegError('corrupted: bad segment length');
    }

    if (SOF_MARKERS.has(marker)) {
      if (i + 9 > end) {
        throw new JpegError('corrupted: truncated SOF');
      }
      const height = buffer.readUInt16BE(i + 5);
      const width = buffer.readUInt16BE(i + 7);
      if (!width || !height) {
        throw new JpegError('corrupted: zero image size');
      }
      return { width, height };
    }

    i += 2 + length;
  }

  throw new JpegError('corrupted: no SOF marker found');
}

module.exports = { parseJpegDimensions, JpegError };
