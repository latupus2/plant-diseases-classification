import { fireEvent, screen, waitFor } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import { describe, expect, it, vi } from 'vitest';
import {
  completedReport,
  errorBodies,
  failedReport,
  healthyReport,
  processingReport,
  REQUEST_ID,
  unsupportedReport,
} from '../../../tests/mocks/fixtures';
import { server } from '../../../tests/mocks/server';
import { renderRoute } from '../../../tests/test-utils';
import type { PredictionReport } from '../../api/types';
import { DISCLAIMER_TEXT } from '../../components/Disclaimer';
import { readHistory, saveHistoryEntry } from '../history/historyStore';

// Fast polling so tests don't wait seconds; the timeout is short for the "busy" case.
vi.mock('../../config', () => ({
  appConfig: { pollIntervalMs: 20, pollTimeoutMs: 300, apiMocking: false },
}));

const path = `/result/${REQUEST_ID}`;

/** Respond `processing` `processingPolls` times, then `final`. */
function reportSequence(
  final: PredictionReport | { status: number; body: { error: string } },
  processingPolls = 1,
) {
  let polls = 0;
  server.use(
    http.get('/api/v1/predictions/:requestId', () => {
      polls += 1;
      if (polls <= processingPolls) return HttpResponse.json(processingReport());
      if ('request_id' in final) return HttpResponse.json(final);
      return HttpResponse.json(final.body, { status: final.status });
    }),
  );
  return () => polls;
}

describe('ResultPage', () => {
  it('shows the waiting state while processing', async () => {
    reportSequence(completedReport(), 1000);
    renderRoute(path);
    expect(await screen.findByRole('heading', { name: 'Analyzing your photo…' })).toBeVisible();
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeVisible();
    expect(screen.queryByText(DISCLAIMER_TEXT)).not.toBeInTheDocument();
  });

  it('cancel goes back to the upload page', async () => {
    reportSequence(completedReport(), 1000);
    const { user, router } = renderRoute(path);
    await user.click(await screen.findByRole('button', { name: 'Cancel' }));
    expect(router.state.location.pathname).toBe('/');
  });

  it('shows a completed diagnosis with names from /classes', async () => {
    const polls = reportSequence(completedReport(), 2);
    renderRoute(path);
    expect(await screen.findByRole('heading', { name: 'Tomato' })).toBeVisible();
    expect(screen.getByText('Likely late blight')).toBeVisible();
    expect(screen.getByLabelText('Model confidence: 92%')).toBeInTheDocument();
    expect(screen.getByLabelText('Tomato · Early Blight: 5%')).toBeInTheDocument();
    expect(screen.getByLabelText('Potato · Late Blight: 2%')).toBeInTheDocument();
    expect(screen.getByText(DISCLAIMER_TEXT)).toBeVisible();
    expect(screen.queryByText(/accuracy/i)).not.toBeInTheDocument();

    // Polling stops once the result is final.
    const settled = polls();
    await new Promise((resolve) => setTimeout(resolve, 100));
    expect(polls()).toBe(settled);
  });

  it('marks a healthy leaf', async () => {
    reportSequence(healthyReport());
    renderRoute(path);
    expect(await screen.findByText('Likely a healthy leaf')).toBeVisible();
    expect(screen.getByText(DISCLAIMER_TEXT)).toBeVisible();
  });

  it('shows raw ids for labels missing from /classes', async () => {
    const report = completedReport();
    report.prediction = {
      ...report.prediction,
      label: 'cactus___spots',
      crop: { id: 'cactus', confidence: 0.9 },
    };
    report.top_k = [{ label: 'cactus___spots', confidence: 0.8 }];
    reportSequence(report);
    renderRoute(path);
    expect(await screen.findByRole('heading', { name: 'cactus' })).toBeVisible();
    expect(screen.getByText('Likely spots')).toBeVisible();
  });

  it('explains an unsupported photo and links to the crops list', async () => {
    reportSequence(unsupportedReport());
    renderRoute(path);
    expect(
      await screen.findByRole('heading', { name: "Couldn't recognize this leaf" }),
    ).toBeVisible();
    expect(screen.getByRole('link', { name: 'See the list of supported crops' })).toHaveAttribute(
      'href',
      '/crops',
    );
    expect(screen.getByText(DISCLAIMER_TEXT)).toBeVisible();
  });

  it('shows the backend message for a failed analysis', async () => {
    reportSequence(failedReport());
    renderRoute(path);
    expect(await screen.findByRole('heading', { name: 'The analysis failed' })).toBeVisible();
    expect(
      screen.getByText('Details: invalid result payload: prediction is required'),
    ).toBeVisible();
  });

  it('treats an unknown status as a generic error', async () => {
    reportSequence({ request_id: REQUEST_ID, status: 'queued' } as unknown as PredictionReport);
    renderRoute(path);
    expect(await screen.findByRole('heading', { name: 'Something went wrong' })).toBeVisible();
  });

  it('says the result is unavailable on 404 and stops polling', async () => {
    const polls = reportSequence({ status: 404, body: errorBodies.notFound }, 0);
    renderRoute(path);
    expect(await screen.findByRole('heading', { name: 'Result not available' })).toBeVisible();
    await new Promise((resolve) => setTimeout(resolve, 100));
    expect(polls()).toBe(1);
  });

  it('keeps polling through a 503 and then shows the result', async () => {
    let polls = 0;
    server.use(
      http.get('/api/v1/predictions/:requestId', () => {
        polls += 1;
        if (polls === 1) return HttpResponse.json(errorBodies.unavailable, { status: 503 });
        return HttpResponse.json(completedReport());
      }),
    );
    renderRoute(path);
    expect(await screen.findByRole('heading', { name: 'Tomato' })).toBeVisible();
  });

  it('shows "Service is busy" after the timeout and can check again', async () => {
    let finished = false;
    server.use(
      http.get('/api/v1/predictions/:requestId', () =>
        HttpResponse.json(finished ? completedReport() : processingReport()),
      ),
    );
    const { user } = renderRoute(path);
    expect(
      await screen.findByRole('heading', { name: 'Service is busy, try again later' }),
    ).toBeVisible();

    finished = true;
    await user.click(screen.getByRole('button', { name: 'Check again' }));
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Tomato' })).toBeVisible());
  });

  it('shows the uploaded photo when it is passed from the upload page', async () => {
    reportSequence(completedReport());
    const { router } = renderRoute('/');
    await router.navigate(path, { state: { previewUrl: 'blob:preview' } });
    expect(await screen.findByRole('img', { name: 'The photo you sent' })).toHaveAttribute(
      'src',
      'blob:preview',
    );
  });
});

describe('ResultPage history', () => {
  const saveProcessing = () =>
    saveHistoryEntry({
      requestId: REQUEST_ID,
      createdAt: new Date().toISOString(),
      status: 'processing',
      label: null,
      confidence: null,
      isHealthy: null,
      thumbnail: 'data:image/jpeg;base64,THUMB',
    });

  it('stores the final result in the history entry', async () => {
    saveProcessing();
    reportSequence(completedReport());
    renderRoute(path);
    await screen.findByRole('heading', { name: 'Tomato' });
    await waitFor(() =>
      expect(readHistory()[0]).toMatchObject({
        status: 'completed',
        label: 'tomato___late_blight',
        confidence: 0.92,
        isHealthy: false,
        thumbnail: 'data:image/jpeg;base64,THUMB',
      }),
    );
  });

  it('stores an unsupported outcome', async () => {
    saveProcessing();
    reportSequence(unsupportedReport());
    renderRoute(path);
    await waitFor(() => expect(readHistory()[0]?.status).toBe('unsupported'));
  });

  it('marks a timeout and updates it when the result arrives', async () => {
    saveProcessing();
    let finished = false;
    server.use(
      http.get('/api/v1/predictions/:requestId', () =>
        HttpResponse.json(finished ? failedReport() : processingReport()),
      ),
    );
    const { user } = renderRoute(path);
    await screen.findByRole('heading', { name: 'Service is busy, try again later' });
    await waitFor(() => expect(readHistory()[0]?.status).toBe('timeout'));

    finished = true;
    await user.click(screen.getByRole('button', { name: 'Check again' }));
    await waitFor(() => expect(readHistory()[0]?.status).toBe('failed'));
  });

  it('keeps the entry as it is on 404', async () => {
    saveProcessing();
    reportSequence({ status: 404, body: errorBodies.notFound }, 0);
    renderRoute(path);
    await screen.findByRole('heading', { name: 'Result not available' });
    expect(readHistory()[0]?.status).toBe('processing');
  });

  it('shows the photo saved in history when opened from the history page', async () => {
    saveProcessing();
    reportSequence(completedReport());
    renderRoute(path);
    expect(await screen.findByRole('img', { name: 'The photo you sent' })).toHaveAttribute(
      'src',
      'data:image/jpeg;base64,THUMB',
    );
  });

  it('falls back to the history photo when the uploaded preview is gone (reload)', async () => {
    saveProcessing();
    reportSequence(completedReport());
    const { router } = renderRoute('/');
    await router.navigate(path, { state: { previewUrl: 'blob:revoked' } });
    const img = await screen.findByRole('img', { name: 'The photo you sent' });
    expect(img).toHaveAttribute('src', 'blob:revoked');
    fireEvent.error(img);
    expect(img).toHaveAttribute('src', 'data:image/jpeg;base64,THUMB');
  });

  it('shows no photo for a result without a saved one', async () => {
    reportSequence(completedReport());
    renderRoute(path);
    await screen.findByRole('heading', { name: 'Tomato' });
    expect(screen.queryByRole('img', { name: 'The photo you sent' })).not.toBeInTheDocument();
  });

  it("doesn't add results that aren't in history", async () => {
    reportSequence(completedReport());
    renderRoute(path);
    await screen.findByRole('heading', { name: 'Tomato' });
    expect(readHistory()).toEqual([]);
  });
});
