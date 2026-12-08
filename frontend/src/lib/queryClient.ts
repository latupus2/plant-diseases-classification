import { QueryClient } from '@tanstack/react-query';

/** Create the app's QueryClient with conservative retry defaults. */
export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: 1,
        refetchOnWindowFocus: false,
      },
    },
  });
}
