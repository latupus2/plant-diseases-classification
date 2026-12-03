import { describe, expect, it } from 'vitest';
import { toClassCatalog } from '../../api/meta';
import { classes } from '../../../tests/mocks/fixtures';
import { createNameLookup } from './nameLookup';

describe('createNameLookup', () => {
  const lookup = createNameLookup(toClassCatalog(classes));

  it('finds names from the catalog', () => {
    expect(lookup.cropName('tomato')).toBe('Tomato');
    expect(lookup.conditionName('tomato___late_blight')).toBe('Late Blight');
    expect(lookup.labelName('tomato___late_blight')).toBe('Tomato · Late Blight');
  });

  it('falls back to raw ids for unknown labels', () => {
    expect(lookup.cropName('cactus')).toBe('cactus');
    expect(lookup.conditionName('cactus___spots')).toBe('spots');
    expect(lookup.labelName('cactus___spots')).toBe('cactus · spots');
  });

  it('works before the catalog has loaded', () => {
    const empty = createNameLookup(undefined);
    expect(empty.labelName('tomato___late_blight')).toBe('tomato · late_blight');
  });
});
