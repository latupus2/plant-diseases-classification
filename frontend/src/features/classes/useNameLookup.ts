import { useMemo } from 'react';
import { useClassCatalog } from '../../api/queries';
import { createNameLookup, type NameLookup } from './nameLookup';

export function useNameLookup(): NameLookup {
  const { data } = useClassCatalog();
  return useMemo(() => createNameLookup(data), [data]);
}
