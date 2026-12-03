import { delay, http, HttpResponse } from 'msw';
import type { PredictionAccepted, PredictionReport } from '../../src/api/types';
import { classes, completedReport, errorBodies, modelInfo, processingReport } from './fixtures';

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** How many GET polls stay "processing" before the default result appears. */
export const POLLS_BEFORE_RESULT = 2;

const pollCounts = new Map<string, number>();

export function resetMockState() {
  pollCounts.clear();
}

/**
 * Default "happy path" handlers mirroring ld-srv.
 * Override per test with server.use(http.get(...)) for other outcomes.
 */
export const handlers = [
  http.get('/api/v1/model', () => HttpResponse.json(modelInfo)),

  http.get('/api/v1/classes', () => HttpResponse.json(classes)),

  http.post('/api/v1/predictions', async ({ request }) => {
    // Read the raw multipart text instead of request.formData(): parsing File
    // parts fails under jsdom, and the mock only needs to know the field exists.
    const multipart = await request.text();
    if (!/name="file"; filename=/.test(multipart)) {
      return HttpResponse.json(errorBodies.missingFile, { status: 400 });
    }
    const requestId = crypto.randomUUID();
    pollCounts.set(requestId, 0);
    await delay(150);
    const body: PredictionAccepted = {
      request_id: requestId,
      status: 'processing',
      report_url: `/api/v1/predictions/${requestId}`,
    };
    return HttpResponse.json(body, { status: 202 });
  }),

  http.get('/api/v1/predictions/:requestId', ({ params }) => {
    const requestId = String(params.requestId);
    if (!UUID_RE.test(requestId) || !pollCounts.has(requestId)) {
      return HttpResponse.json(errorBodies.notFound, { status: 404 });
    }
    const polls = (pollCounts.get(requestId) ?? 0) + 1;
    pollCounts.set(requestId, polls);
    const report: PredictionReport =
      polls <= POLLS_BEFORE_RESULT ? processingReport(requestId) : completedReport(requestId);
    return HttpResponse.json(report);
  }),
];
