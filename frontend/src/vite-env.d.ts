/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_POLL_INTERVAL_MS?: string;
  readonly VITE_POLL_TIMEOUT_MS?: string;
  readonly VITE_API_MOCKING?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
