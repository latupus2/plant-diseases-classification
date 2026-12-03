import '@testing-library/jest-dom/vitest';
import { cleanup } from '@testing-library/react';
import { afterAll, afterEach, beforeAll } from 'vitest';
import { resetMockState } from './mocks/handlers';
import { server } from './mocks/server';

// jsdom has no matchMedia; MUI's color scheme code needs it.
if (!window.matchMedia) {
  window.matchMedia = (query: string) =>
    ({
      matches: false,
      media: query,
      onchange: null,
      addListener: () => {},
      removeListener: () => {},
      addEventListener: () => {},
      removeEventListener: () => {},
      dispatchEvent: () => false,
    }) as MediaQueryList;
}

// fetch shim, so app code behaves like in a browser:
// 1. App code uses relative URLs (/api/v1/...). Node's fetch can't resolve them,
//    so resolve against the jsdom origin.
// 2. Multipart bodies built from jsdom FormData/File reach MSW with a broken
//    content-length. Serialize them first: `new Request()` (Vitest's jsdom-aware
//    version) encodes the body, then it is sent as a plain ArrayBuffer.
// It must wrap the MSW-patched fetch, so install it after server.listen().
let fetchBeforeShim: typeof fetch;

beforeAll(() => {
  server.listen({ onUnhandledFrame: 'error' });
  fetchBeforeShim = globalThis.fetch;
  const mswFetch = globalThis.fetch;
  globalThis.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url =
      typeof input === 'string' && input.startsWith('/')
        ? new URL(input, window.location.origin)
        : input;
    const request = new Request(url, init);
    if (!request.body) return mswFetch(request);
    return mswFetch(request.url, {
      method: request.method,
      headers: request.headers,
      body: await request.arrayBuffer(),
      signal: init?.signal ?? null,
    });
  };
});

afterEach(() => {
  cleanup();
  server.resetHandlers();
  resetMockState();
  localStorage.clear();
});

afterAll(() => {
  globalThis.fetch = fetchBeforeShim;
  server.close();
});
