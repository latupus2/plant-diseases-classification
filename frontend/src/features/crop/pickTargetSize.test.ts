import { describe, expect, it } from 'vitest';
import { maxZoomFor, pickTargetSize } from './pickTargetSize';

const sizes = [256, 512, 1024];

describe('pickTargetSize', () => {
  it.each([
    [255, null],
    [256, 256],
    [511, 256],
    [512, 512],
    [1000, 512],
    [1024, 1024],
    [4000, 1024],
  ])('crop side %i → %s', (side, expected) => {
    expect(pickTargetSize(side, sizes)).toBe(expected);
  });

  it('returns null when no sizes are known', () => {
    expect(pickTargetSize(2000, [])).toBeNull();
  });
});

describe('maxZoomFor', () => {
  it('stops zooming at the smallest allowed size', () => {
    expect(maxZoomFor(1024, sizes)).toBe(4);
    expect(maxZoomFor(256, sizes)).toBe(1);
    expect(maxZoomFor(200, sizes)).toBe(1);
  });
});
