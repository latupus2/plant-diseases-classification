// DTOs of the ld-srv backend, exactly as it responds today (see ld-srv README).
// Only src/api/ may depend on these shapes directly.

export type ReportStatus = 'processing' | 'completed' | 'unsupported' | 'failed';

/** 202 response of POST /api/v1/predictions */
export interface PredictionAccepted {
  request_id: string;
  status: 'processing';
  report_url: string;
}

export interface ModelRef {
  name: string;
  version: string;
}

export interface ClassScore {
  label: string;
  confidence: number;
}

export interface PredictionDto {
  label: string;
  crop: { id: string; confidence: number };
  condition: { id: string; is_healthy: boolean; confidence: number };
  confidence: number;
}

export interface ProcessingReport {
  request_id: string;
  status: 'processing';
  created_at: string;
  width: number;
  height: number;
}

export interface CompletedReport {
  request_id: string;
  status: 'completed';
  model: ModelRef | null;
  prediction: PredictionDto;
  top_k: ClassScore[];
  inference_ms: number;
  created_at: string;
  completed_at: string;
}

export interface UnsupportedReport {
  request_id: string;
  status: 'unsupported';
  model: ModelRef | null;
  prediction: null;
  top_k: ClassScore[];
  inference_ms: number;
  error: string | null;
  created_at: string;
  completed_at: string;
}

export interface FailedReport {
  request_id: string;
  status: 'failed';
  model: ModelRef | null;
  error: string;
  inference_ms?: number;
  created_at: string;
  completed_at: string;
}

/** GET /api/v1/predictions/:id */
export type PredictionReport =
  | ProcessingReport
  | CompletedReport
  | UnsupportedReport
  | FailedReport;

/** GET /api/v1/model */
export interface ModelInfo {
  name: string;
  version: string;
  input: {
    formats: string[];
    /** e.g. "512x512" */
    sizes: string[];
    max_file_size_mb: number;
  };
  result_ttl_hours: number;
}

/** GET /api/v1/classes */
export interface ClassesCatalog {
  version: string;
  crops: { id: string; name_en: string; name_ru: string }[];
  conditions: {
    label: string;
    crop_id: string;
    condition_id: string;
    is_healthy: boolean;
    name_en: string;
    name_ru: string;
  }[];
}

/** Every ld-srv error body: 400 / 404 / 503 / 500 */
export interface ErrorBody {
  error: string;
}
