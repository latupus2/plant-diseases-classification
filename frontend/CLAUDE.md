# CLAUDE.md

Guidance for Claude Code when working in this repository. See `README.md` for the full
architecture, user flow and configuration.

## What this is

React SPA for plant leaf disease diagnosis. The user picks a photo, crops it to a square,
and uploads it to the **ld-srv** backend. The UI polls until the result is ready and
shows crop, condition and confidence. This repo is **UI only**; the backend is a separate
repo (`ld-srv`, Node/Express + Redis + Python worker).

## Stack (decided, don't swap without asking)

Node 24 · Vite 8 · React 19 · TypeScript 6.0 (strict) · MUI 9 · TanStack Query 5 ·
React Router 8 (`react-router` package, no `react-router-dom`) · react-easy-crop ·
Vitest 5 + React Testing Library + jsdom + MSW 3 · Playwright · ESLint 10 + Prettier ·
Docker (`node:24-alpine` build → `nginx:1.29-alpine`).

Not used: Tailwind, Redux, i18n libraries (UI is English-only), a camera/capture flow.
Keep TypeScript on `~6.0`: typescript-eslint doesn't support TS 7 yet.

## Commands

```bash
npm run dev          # Vite on :5173, /api proxied to VITE_BACKEND_URL (ld-srv must run)
npm run dev:mock     # Vite on :5173, /api answered by MSW in the browser (no backend)
npm run check        # typecheck + lint + format:check + unit tests (run before committing)
npm test             # Vitest only; npm run test:watch for watch mode
npm run build        # tsc -b + vite build → dist/
npm run lint:fix && npm run format
npm run test:e2e     # Playwright vs E2E_BASE_URL (default :5173); first: npx playwright install chromium
docker compose up --build   # nginx on :3000, /api → BACKEND_URL, GET /healthz for liveness
```

`.claude/launch.json` has `ui-dev` and `ui-dev-mocked` presets for the preview tools.
The app's built-in browser pane **cannot register service workers**, so `dev:mock` doesn't
work there. Use `ui-dev` with a running ld-srv, or check mocked mode in Playwright/Chrome.

## Hard rules

1. **Backend contract = ld-srv as implemented**, not the shapes in `web_spec_v2.md`.
   - `POST /api/v1/predictions`, multipart field **`file`** → `202 {request_id, status, report_url}`
   - `GET /api/v1/predictions/:id` → `status`: `processing` | `completed` | `unsupported` | `failed`
   - `GET /api/v1/model` → `input.sizes` (e.g. `"512x512"`), `input.max_file_size_mb`
   - `GET /api/v1/classes` → `crops[]`, `conditions[]` (use `name_en`)
   - Errors: `{ "error": "<string>" }`; 400 invalid input, 404 unknown/expired (24 h), 503 backend down.
2. **All backend access goes through `src/api/`.** Components and hooks never call
   `fetch` or build URLs themselves. ESLint enforces this: `fetch` is a restricted global
   outside `src/api/`, `src/mocks/` and `tests/`. DTO types already exist in
   `src/api/types.ts`. If the backend changes, only `src/api/` should change.
3. **Relative URLs only** (`/api/v1/...`). Never hardcode a backend host in app code. The
   Vite proxy (dev) and nginx (prod) handle routing, and ld-srv has no CORS.
4. **Uploads are always square JPEGs of an allowed size.** Flow: user crops a square →
   pick the **largest size from `/api/v1/model` `input.sizes` that is ≤ crop side** →
   canvas resize → JPEG (q≈0.9). If the crop is smaller than the smallest allowed size,
   disable upload and explain why. Never hardcode `256/512/1024`; read them from `/model`.
5. **Polling:** every `VITE_POLL_INTERVAL_MS` (1 s); stop on any non-`processing` status,
   on 404, or after `VITE_POLL_TIMEOUT_MS` (60 s). On timeout show "Service is busy, try
   again later" and keep the `request_id` in history. Use TanStack Query `refetchInterval`;
   don't write ad-hoc `setInterval` loops.
6. **Don't invent model semantics.** Don't compute `uncertain`, thresholds or warnings in
   the UI. Show what the backend returns. Show unknown statuses as a generic error.
7. **Names come from `/api/v1/classes`**, looked up by `label` / `crop.id`. Never hardcode
   crop or disease lists. If a label is missing from the classes file, show the raw id.
8. **Result wording:** "likely …", confidence as a whole percent, never "accuracy". Every
   result view shows the disclaimer: "This result is for reference only and does not
   replace a consultation with an agronomist."
9. **History is client-side only** (`localStorage`, capped list, small thumbnails, no
   EXIF). Entries older than 24 h are marked expired. Wrap every storage access in
   try/catch. Decided: no server-side history (no `/api/v1/history`, no `X-Client-Id`).
   Code is in `src/features/history/`: `historyStore.ts` (key `ml-ops-ui:history:v1`,
   max 50 entries, dropped after 30 days, drops old thumbnails when the quota is full),
   `makeThumbnail.ts` (≤320 px JPEG data URL via canvas, mock it in tests) and
   `useHistory()` / `useHistoryEntry()`. `UploadPage` saves a `processing` entry (with
   thumbnail) _before_ navigating to the result; `ResultPage` only updates existing
   entries through `useRecordOutcome()` (final status, `timeout`; a 404 leaves the entry
   unchanged). `ResultPage` shows the uploaded blob preview, or the history thumbnail when
   there is none (opened from History, direct link, reload).
10. **Responsive is required.** Mobile gallery upload is the main scenario. Test at
    phone width.

## Conventions

- Feature folders under `src/features/<feature>/` (upload, crop, prediction, history,
  classes). Shared UI in `src/components/`, MUI theme in `src/theme/`.
- Function components + hooks only. Named exports. One component per file.
- Use MUI `sx` / theme tokens for styling. No inline hex colors; both light and dark
  themes must work.
- Providers live in `src/AppProviders.tsx` and are shared by `main.tsx` and tests. Typed
  env settings are in `src/config.ts`. Don't read `import.meta.env` elsewhere, except
  `import.meta.env.DEV` guards that must stay inline for tree-shaking.
- Tests sit next to the code (`*.test.tsx`). Render with `renderWithProviders()` or
  `renderRoute(path)` from `tests/test-utils.tsx`.
- MSW: `tests/mocks/handlers.ts` is the default happy path (2 polls of `processing`, then
  `completed`). `tests/mocks/fixtures.ts` has ld-srv-exact bodies for `completed`,
  healthy, `unsupported`, `failed` and the 400/404/503 error texts. Override per test
  with `server.use(...)`. `tests/mocks/classes.json` is a copy of ld-srv's
  `config/classes.json`; re-copy it when the backend's file changes.
- Every result and error state needs a component test.

### Test-environment pitfalls (already handled, don't undo)

- `tests/setup.ts` wraps `fetch` _after_ `server.listen()`. The wrapper resolves relative
  URLs against the jsdom origin and serializes request bodies to an ArrayBuffer. Without
  it, relative URLs fail under Node and multipart uploads with jsdom `File` objects fail
  with a content-length mismatch.
- In MSW handlers, don't call `request.formData()` on uploads (it throws under jsdom).
  Read `request.text()` and match the multipart text instead.
- MSW 3 renamed `onUnhandledRequest` to `onUnhandledFrame`.
- jsdom has no `matchMedia` or canvas. `matchMedia` is stubbed in setup. Canvas/image code
  (crop export) must be behind a small module that tests can mock with `vi.mock`.

## Docker

- `Dockerfile`: stage 1 `node:24-alpine` (`npm ci && npm run build`), stage 2
  `nginx:1.29-alpine` serving `dist/`. `VITE_*` values are build args.
- `docker/nginx.conf.template`: SPA fallback, `location /api/ { proxy_pass ${BACKEND_URL}; }`,
  `client_max_body_size 16m`, `/healthz`, a 404 for `mockServiceWorker.js`, and long
  caching for `/assets/`. It is rendered at container start by the nginx image's envsubst
  templates. `NGINX_ENVSUBST_FILTER` limits substitution to `BACKEND_URL`, so nginx's own
  `$vars` are safe.
- `docker-compose.yml` runs **only** the UI service. ld-srv runs from its own repo. Use
  `BACKEND_URL=http://host.docker.internal:8081` for a host-run backend.
- The image is a production build: `ReactQueryDevtools` (bottom-left button) and MSW are
  behind inline `import.meta.env.DEV` checks in `main.tsx`, so they are not in the bundle.
  Keep those checks inline.

## Open items (ask the user, don't decide)

- If ld-srv moves toward `web_spec_v2.md` (`state` + `status`, `uncertain`, `warnings`,
  structured error codes), update `src/api/` and the result views.
- The backend has no server-side timeout, so the UI's 60 s limit is the only cutoff.
