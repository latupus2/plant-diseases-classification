import { http, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';
import {
  completedReport,
  errorBodies,
  failedReport,
  modelInfo,
  REQUEST_ID,
  unsupportedReport,
} from '../../tests/mocks/fixtures';
import { server } from '../../tests/mocks/server';
import { ApiError, apiRequest } from './client';
import { fetchClassCatalog, fetchModelSummary, parseSquareSizes } from './meta';
import { submitPrediction, toPredictionOutcome } from './predictions';
import type { PredictionReport } from './types';

describe('apiRequest', () => {
  it('turns an ld-srv error body into an ApiError', async () => {
    server.use(
      http.get('/api/v1/model', () => HttpResponse.json(errorBodies.unavailable, { status: 503 })),
    );
    const error = await apiRequest('/api/v1/model').catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(503);
    expect((error as ApiError).message).toBe('service is temporarily unavailable');
    expect((error as ApiError).isUnavailable).toBe(true);
  });

  it('falls back to a generic message for non-JSON errors', async () => {
    server.use(http.get('/api/v1/model', () => new HttpResponse('<html>', { status: 502 })));
    await expect(apiRequest('/api/v1/model')).rejects.toThrow('Request failed with status 502');
  });

  it('reports network failures as status 0', async () => {
    server.use(http.get('/api/v1/model', () => HttpResponse.error()));
    const error = (await apiRequest('/api/v1/model').catch((e: unknown) => e)) as ApiError;
    expect(error.status).toBe(0);
    expect(error.isUnavailable).toBe(true);
  });
});

describe('meta', () => {
  it('parses allowed square sizes in ascending order', () => {
    expect(parseSquareSizes(['1024x1024', '256x256', '640x480', 'junk', '512x512'])).toEqual([
      256, 512, 1024,
    ]);
  });

  it('maps /model to a summary', async () => {
    await expect(fetchModelSummary()).resolves.toEqual({
      name: modelInfo.name,
      version: modelInfo.version,
      allowedSizes: [256, 512, 1024],
      maxFileBytes: 15 * 1024 * 1024,
      resultTtlHours: 24,
    });
  });

  it('maps /classes using English names', async () => {
    const catalog = await fetchClassCatalog();
    expect(catalog.crops).toContainEqual({ id: 'tomato', name: 'Tomato' });
    expect(catalog.conditions).toContainEqual({
      label: 'tomato___late_blight',
      cropId: 'tomato',
      conditionId: 'late_blight',
      isHealthy: false,
      name: 'Late Blight',
    });
  });
});

describe('predictions', () => {
  it('uploads the image in the "file" field and returns the request id', async () => {
    const id = await submitPrediction(
      new Blob([new Uint8Array([0xff, 0xd8])], { type: 'image/jpeg' }),
    );
    expect(id).toMatch(/^[0-9a-f-]{36}$/);
  });

  it('maps every ld-srv status', () => {
    expect(toPredictionOutcome(completedReport()).kind).toBe('completed');
    expect(toPredictionOutcome(unsupportedReport())).toMatchObject({
      kind: 'unsupported',
      message: null,
      topK: [],
    });
    expect(toPredictionOutcome(failedReport())).toEqual({
      kind: 'failed',
      requestId: REQUEST_ID,
      message: 'invalid result payload: prediction is required',
    });
    const odd = { request_id: REQUEST_ID, status: 'queued' } as unknown as PredictionReport;
    expect(toPredictionOutcome(odd)).toEqual({
      kind: 'unknown',
      requestId: REQUEST_ID,
      status: 'queued',
    });
  });

  it('maps a completed prediction', () => {
    const outcome = toPredictionOutcome(completedReport());
    expect(outcome).toMatchObject({
      kind: 'completed',
      prediction: {
        label: 'tomato___late_blight',
        cropId: 'tomato',
        conditionId: 'late_blight',
        isHealthy: false,
        confidence: 0.92,
      },
    });
  });
});
