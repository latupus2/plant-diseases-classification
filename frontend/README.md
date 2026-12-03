# ml-ops-ui

Web UI for the **plant leaf disease diagnosis** project. A user picks a photo of a leaf
from their gallery or file system, crops it to a square, and sends it for analysis.
The UI then shows the **crop**, whether the leaf is **healthy**, the **disease** (if any)
and how **confident** the model is.

The UI is a React single-page app. It talks only to the **ld-srv** backend (Node.js/Express).
ld-srv queues the image in Redis, an external Python worker runs the model, and the UI
polls ld-srv until the result is ready.

> Status: the upload → crop → result flow, history (stored in the browser), the supported
> crops page and the model footer are implemented.

## Architecture

```
 Browser (React SPA)
      │  same origin: /, /api/*
      ▼
 ┌──────────────────────────┐
 │  ml-ops-ui container     │
 │  nginx                   │
 │   ├─ /        → static SPA build (index.html fallback)
 │   └─ /api/*   → reverse proxy → ${BACKEND_URL}
 └──────────────────────────┘
      │
      ▼
 ld-srv (Express) ──► Redis (cache + queue) ──► ML worker (Python)
```

- The browser only ever calls **its own origin**. nginx proxies `/api/*` to ld-srv, so
  the backend needs no CORS configuration (ld-srv has none).
- In local development the Vite dev server does the same proxying.
- This repository contains **only the UI container**. ld-srv, Redis and the worker are
  started from the backend repository.

## Tech stack

| Concern                  | Choice                                                                             | Major version    |
| ------------------------ | ---------------------------------------------------------------------------------- | ---------------- |
| Runtime (dev and build)  | Node.js LTS                                                                        | 24               |
| Build tool               | Vite                                                                               | 8                |
| Language / framework     | TypeScript (strict) + React                                                        | TS 6.0, React 19 |
| Components / theming     | MUI (Material UI) with `@mui/icons-material`; light/dark theme                     | 9                |
| Server state, polling    | TanStack Query (+ devtools button in `npm run dev` only)                           | 5                |
| Routing                  | React Router (`react-router` package)                                              | 8                |
| Image cropping           | `react-easy-crop` (square aspect) + Canvas API for resizing/encoding               | 6                |
| Unit / component tests   | Vitest + React Testing Library + jsdom                                             | Vitest 5         |
| API mocking (tests, dev) | MSW (Mock Service Worker)                                                          | 3                |
| End-to-end tests         | Playwright                                                                         | 1.x              |
| Lint / format            | ESLint (flat config, typescript-eslint) + Prettier                                 | ESLint 10        |
| Runtime container        | Multi-stage Docker: `node:24-alpine` (build) → `nginx:1.29-alpine` (serve + proxy) |                  |

Exact versions are in `package.json` / `package-lock.json`. TypeScript is pinned to `~6.0`
because typescript-eslint does not support TypeScript 7 yet.

## Backend contract (ld-srv)

The UI targets **ld-srv as it is implemented today**, not the response shapes in
`web_spec_v2.md`. All backend calls go through one adapter module (`src/api/`), so a
future backend change touches only that module.

| Method | Path                      | Used for                                                                                                              |
| ------ | ------------------------- | --------------------------------------------------------------------------------------------------------------------- |
| `POST` | `/api/v1/predictions`     | Upload. `multipart/form-data`, field **`file`**. Returns `202 {request_id, status: "processing", report_url}`         |
| `GET`  | `/api/v1/predictions/:id` | Poll the report. `status`: `processing` → `completed` \| `unsupported` \| `failed`                                    |
| `GET`  | `/api/v1/model`           | Model name/version and input constraints: `input.formats`, `input.sizes` (e.g. `"512x512"`), `input.max_file_size_mb` |
| `GET`  | `/api/v1/classes`         | Crop and condition names (`crops[]`, `conditions[]` with `name_en`)                                                   |

Input rules enforced by ld-srv:

- **JPEG only** (checked by file signature, not `Content-Type`).
- **Square only**, with a side from the allowed list (default `256`, `512`, `1024`;
  read it from `/api/v1/model`, don't hardcode).
- Up to `max_file_size_mb` (default 15 MB).

Errors come back as `{ "error": "<plain text>" }`: `400` for invalid input, `404` for an
unknown or expired request (results are kept 24 h), `503` when Redis or the queue is down.

## User flow

1. **Pick a photo.** "Choose photo" button (`<input type="file">`) and drag-and-drop on
   desktop. Any image the browser can decode is accepted (JPEG/PNG/WebP), because the UI
   re-encodes to JPEG anyway. A static "how to take a good photo" panel with short tips
   sits above the picker.
2. **Crop.** The user selects a square region. The crop must be at least the smallest
   allowed size (256 source px), otherwise "Analyze" stays disabled with an explanation.
3. **Export.** The UI picks the **largest allowed size that is ≤ the crop size**, resizes
   the region to it on a canvas, and encodes JPEG at quality ≈ 0.9. EXIF orientation is
   applied by the browser when decoding.
4. **Upload** to `POST /api/v1/predictions`.
5. **Wait.** Poll `GET /api/v1/predictions/:id` every **1 s**, show a progress indicator
   and a Cancel button. After **60 s** without a final status, show "Service is busy,
   try again later". The `request_id` is kept in history so the user can check again
   later.
6. **Result.**
   - `completed`: crop name, condition name (healthy → green indicator), confidence as a
     whole percent, `top_k` as a list with bars. Wording: "likely", not "diagnosed".
   - `unsupported`: "Couldn't recognize this leaf" plus the list of supported crops.
   - `failed`: generic error, with the backend's message when present.
   - Disclaimer on every result: _"This result is for reference only and does not
     replace a consultation with an agronomist."_

Other screens and features:

- **Supported crops** page, built from `/api/v1/classes`.
- **History** (`/history`, stored in the browser): recent checks saved in `localStorage`
  with a thumbnail (≤320 px, re-encoded without EXIF), status, likely label and
  confidence. Opening a check shows its result page with the saved photo. Entries older
  than 24 h are marked expired and can't be opened, because the backend no longer has
  them. At most 50 entries, each kept 30 days; delete one or clear all.
  Nothing is stored on the server, so history belongs to one browser profile and one
  site address: it is shared by tabs and survives reloads, but a private window, another
  browser or another device starts empty. Safari may delete it after 7 days without a
  visit. It is functional storage the user asked for (no tracking), so no consent banner
  is used; mention it in the privacy notice.
- **Dark theme** toggle (MUI color scheme, remembered in `localStorage`).
- **Footer** with model name and version from `/api/v1/model`.
- **Responsive** layout: phone (main scenario: gallery upload) and desktop.
- Supported browsers: the last two versions of Chrome, Safari and Firefox, desktop and mobile.
- UI language: English.

## Repository layout

```
ml-ops-ui/
├─ .claude/launch.json        # dev-server presets for Claude Code (ui-dev, ui-dev-mocked)
├─ public/
│  ├─ examples/               # reserved for good/bad photo examples (empty, kept by .gitkeep)
│  └─ mockServiceWorker.js    # MSW worker, generated; used only by `npm run dev:mock`
├─ src/
│  ├─ api/                    # the only place that knows ld-srv URLs and shapes
│  │  ├─ types.ts             # ld-srv DTO types
│  │  ├─ client.ts            # fetch wrapper, ApiError
│  │  ├─ models.ts            # UI-facing models (DTOs are mapped to these)
│  │  ├─ predictions.ts       # upload + get report
│  │  ├─ meta.ts              # /model, /classes
│  │  └─ queries.ts           # TanStack Query options and hooks, polling
│  ├─ features/
│  │  ├─ upload/              # UploadPage: picker, drag-and-drop, photo tips, history save
│  │  ├─ crop/                # cropper, size picking, canvas export
│  │  ├─ prediction/          # ResultPage: polling hook, waiting state, result views
│  │  ├─ history/             # HistoryPage, localStorage store, thumbnails, result sync
│  │  └─ classes/             # CropsPage, class name lookup
│  ├─ components/             # AppLayout, ModelFooter, Disclaimer, ThemeToggle, NotFoundPage
│  ├─ mocks/browser.ts        # MSW browser worker for mocked dev mode
│  ├─ theme/theme.ts          # MUI theme, light/dark color schemes
│  ├─ lib/queryClient.ts      # TanStack Query client factory (retry, refetch defaults)
│  ├─ AppProviders.tsx        # theme + query providers (shared with tests)
│  ├─ config.ts               # typed VITE_* settings
│  ├─ routes.tsx              # route tree
│  └─ main.tsx                # entry point
├─ tests/
│  ├─ setup.ts                # jest-dom, MSW server, fetch shim, matchMedia
│  ├─ test-utils.tsx          # renderWithProviders(), renderRoute()
│  ├─ mocks/                  # MSW handlers + fixtures mirroring ld-srv, classes.json copy
│  ├─ unit/                   # tests that don't belong next to a component
│  └─ e2e/                    # Playwright specs (smoke, full diagnosis + history flow)
├─ docker/
│  └─ nginx.conf.template     # SPA fallback + /api proxy to ${BACKEND_URL}
├─ Dockerfile
├─ docker-compose.yml         # runs only the UI container
├─ .env.example / .env.mock
├─ eslint.config.js · .prettierrc.json · playwright.config.ts · vite.config.ts
├─ CLAUDE.md
└─ README.md
```

## Getting started

### Prerequisites

- Node.js 24 LTS and npm (`.nvmrc` pins 24).
- Docker (for the container).
- A running ld-srv, unless you use the mocked mode. From the backend repo:
  `docker compose up -d redis`, then `npm start`, and `python fake_worker.py` for fake
  results (it answers after about 10 s).

### Local development

```bash
cp .env.example .env
npm install
npm run dev            # http://localhost:5173, /api proxied to VITE_BACKEND_URL
npm run dev:mock       # same, but /api is answered in the browser by MSW (no backend needed)
```

| Script                                    | What it does                                                                      |
| ----------------------------------------- | --------------------------------------------------------------------------------- |
| `npm run dev` / `npm run dev:mock`        | Vite dev server against ld-srv / against MSW mocks                                |
| `npm run build`                           | Type-check and build to `dist/`                                                   |
| `npm run preview`                         | Serve the production build locally (also proxies `/api`)                          |
| `npm run typecheck`                       | `tsc -b` only                                                                     |
| `npm run lint` / `npm run lint:fix`       | ESLint                                                                            |
| `npm run format` / `npm run format:check` | Prettier                                                                          |
| `npm test` / `npm run test:watch`         | Vitest unit and component tests (MSW-mocked backend)                              |
| `npm run test:e2e`                        | Playwright against a running UI (`E2E_BASE_URL`, default `http://localhost:5173`) |
| `npm run check`                           | typecheck + lint + format check + unit tests: run before every commit             |

Before the first e2e run, download the browser once: `npx playwright install chromium`.

### Docker

Builds and serves the production UI; only Docker is needed on the machine (no Node).
ld-srv must be running separately (see Prerequisites).

```bash
docker compose up --build    # http://localhost:3000
```

This is a production build: no hot reload, no mocked mode, and no TanStack Query devtools
(the round button in the bottom-left corner of `npm run dev`). Rebuild after code changes.
History is per site address, so `localhost:3000` and `localhost:5173` keep separate lists.

The image is built in two stages: `node:24-alpine` runs `npm ci && npm run build`, then
`nginx:1.29-alpine` serves `dist/`. The proxy target is set at **container start** via
`BACKEND_URL` (nginx's built-in `envsubst` templates), so one image works in any environment.
`GET /healthz` answers `ok` from nginx itself and drives the container health check.

When ld-srv runs on the host machine, use `BACKEND_URL=http://host.docker.internal:8081`.
When it runs in Docker, put both containers on a shared network and use the service name,
for example `http://ld-srv:8081`.

## Configuration

| Variable                | Where        | Default                            | Description                                                           |
| ----------------------- | ------------ | ---------------------------------- | --------------------------------------------------------------------- |
| `VITE_BACKEND_URL`      | dev (`.env`) | `http://localhost:8081`            | Vite dev-server proxy target for `/api`                               |
| `BACKEND_URL`           | container    | `http://host.docker.internal:8081` | nginx proxy target for `/api`                                         |
| `UI_PORT`               | compose      | `3000`                             | Host port mapped to nginx `:80`                                       |
| `VITE_POLL_INTERVAL_MS` | build        | `1000`                             | Polling interval                                                      |
| `VITE_POLL_TIMEOUT_MS`  | build        | `60000`                            | Give up polling after this long                                       |
| `VITE_API_MOCKING`      | dev          | `false` (`true` in `.env.mock`)    | Serve `/api` from MSW in the browser; ignored in production builds    |
| `E2E_BASE_URL`          | Playwright   | `http://localhost:5173`            | Where e2e tests point (use `http://localhost:3000` for the container) |

nginx sets `client_max_body_size` above the backend limit (16m), so the backend, not the
proxy, reports oversized uploads.

## Related documents

- `web_spec_v2.md`: the overall product spec (frontend, backend and ML). For
  request/response shapes, ld-srv's actual behavior wins (see above).
- ld-srv `README.md`: the backend API and queue contract.
