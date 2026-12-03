// Response bodies copied from ld-srv's behavior (src/routes/*.js, src/services/consumer.js).
import type {
  ClassesCatalog,
  CompletedReport,
  FailedReport,
  ModelInfo,
  ProcessingReport,
  UnsupportedReport,
} from '../../src/api/types';
import classesJson from './classes.json';

export const REQUEST_ID = '5f6a7b8c-9d0e-4f1a-8b2c-3d4e5f6a7b8c';
const CREATED_AT = '2026-11-18T10:00:00.000Z';
const COMPLETED_AT = '2026-11-18T10:00:03.120Z';

export const modelInfo: ModelInfo = {
  name: 'resnet50_twohead',
  version: '2026.2',
  input: {
    formats: ['jpg'],
    sizes: ['256x256', '512x512', '1024x1024'],
    max_file_size_mb: 15,
  },
  result_ttl_hours: 24,
};

export const classes: ClassesCatalog = classesJson;

export const processingReport = (requestId = REQUEST_ID): ProcessingReport => ({
  request_id: requestId,
  status: 'processing',
  created_at: CREATED_AT,
  width: 512,
  height: 512,
});

export const completedReport = (requestId = REQUEST_ID): CompletedReport => ({
  request_id: requestId,
  status: 'completed',
  model: { name: 'resnet50_twohead', version: '2026.2' },
  prediction: {
    label: 'tomato___late_blight',
    crop: { id: 'tomato', confidence: 0.99 },
    condition: { id: 'late_blight', is_healthy: false, confidence: 0.93 },
    confidence: 0.92,
  },
  top_k: [
    { label: 'tomato___late_blight', confidence: 0.92 },
    { label: 'tomato___early_blight', confidence: 0.05 },
    { label: 'potato___late_blight', confidence: 0.02 },
  ],
  inference_ms: 42,
  created_at: CREATED_AT,
  completed_at: COMPLETED_AT,
});

export const healthyReport = (requestId = REQUEST_ID): CompletedReport => ({
  ...completedReport(requestId),
  prediction: {
    label: 'tomato___healthy',
    crop: { id: 'tomato', confidence: 0.98 },
    condition: { id: 'healthy', is_healthy: true, confidence: 0.97 },
    confidence: 0.95,
  },
  top_k: [
    { label: 'tomato___healthy', confidence: 0.95 },
    { label: 'tomato___early_blight', confidence: 0.03 },
  ],
});

export const unsupportedReport = (requestId = REQUEST_ID): UnsupportedReport => ({
  request_id: requestId,
  status: 'unsupported',
  model: { name: 'resnet50_twohead', version: '2026.2' },
  prediction: null,
  top_k: [],
  inference_ms: 40,
  error: null,
  created_at: CREATED_AT,
  completed_at: COMPLETED_AT,
});

export const failedReport = (requestId = REQUEST_ID): FailedReport => ({
  request_id: requestId,
  status: 'failed',
  model: null,
  error: 'invalid result payload: prediction is required',
  created_at: CREATED_AT,
  completed_at: COMPLETED_AT,
});

/** Exact ld-srv error texts, handy for server.use() overrides in tests. */
export const errorBodies = {
  missingFile: { error: 'multipart field "file" with a .jpg image is required' },
  notJpeg: { error: 'invalid image: not a jpeg file' },
  badSize: { error: 'unsupported size 640x480, allowed: 256x256, 512x512, 1024x1024' },
  tooLarge: { error: 'file too large, max 15 MB' },
  notFound: { error: 'not found: unknown request id or result has expired' },
  unavailable: { error: 'service is temporarily unavailable' },
} as const;
