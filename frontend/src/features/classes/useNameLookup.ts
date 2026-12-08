import { useMemo } from 'react';
import { useClassCatalog } from '../../api/queries';
import { createNameLookup, type NameLookup } from './nameLookup';

/** Memoized crop/condition name lookup backed by the class catalog query. */
export function useNameLookup(): NameLookup {
  const { data } = useClassCatalog();
  return useMemo(() => createNameLookup(data), [data]);
}
