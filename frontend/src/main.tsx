import { ReactQueryDevtools } from '@tanstack/react-query-devtools';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { createBrowserRouter, RouterProvider } from 'react-router';
import { AppProviders } from './AppProviders';
import { appConfig } from './config';
import { createQueryClient } from './lib/queryClient';
import { routes } from './routes';

async function enableMocking() {
  // import.meta.env.DEV must be checked inline so production builds drop MSW entirely.
  if (!import.meta.env.DEV || !appConfig.apiMocking) return;
  const { worker } = await import('./mocks/browser');
  await worker.start({ onUnhandledFrame: 'bypass' });
}

const router = createBrowserRouter(routes);
const queryClient = createQueryClient();

await enableMocking();

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <AppProviders queryClient={queryClient}>
      <RouterProvider router={router} />
      {import.meta.env.DEV && <ReactQueryDevtools buttonPosition="bottom-left" />}
    </AppProviders>
  </StrictMode>,
);
