import { setupWorker } from 'msw/browser';
import { handlers } from '../../tests/mocks/handlers';

/** Dev-only: enabled with VITE_API_MOCKING=true, lets the UI run without ld-srv. */
export const worker = setupWorker(...handlers);
