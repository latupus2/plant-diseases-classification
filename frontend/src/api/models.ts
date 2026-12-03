// UI-facing models. src/api/ maps ld-srv DTOs (types.ts) to these, so a backend
// change touches only src/api/.

export interface ModelRef {
  name: string;
  version: string;
}

export interface ScoredLabel {
  label: string;
  confidence: number;
}

export interface Prediction {
  label: string;
  cropId: string;
  cropConfidence: number;
  conditionId: string;
  conditionConfidence: number;
  isHealthy: boolean;
  confidence: number;
}

interface ReportBase {
  requestId: string;
}

export interface ProcessingOutcome extends ReportBase {
  kind: 'processing';
}

export interface CompletedOutcome extends ReportBase {
  kind: 'completed';
  model: ModelRef | null;
  prediction: Prediction;
  topK: ScoredLabel[];
  inferenceMs: number;
}

export interface UnsupportedOutcome extends ReportBase {
  kind: 'unsupported';
  model: ModelRef | null;
  topK: ScoredLabel[];
  message: string | null;
}

export interface FailedOutcome extends ReportBase {
  kind: 'failed';
  message: string;
}

/** A status this UI doesn't know. Shown as a generic error, never interpreted. */
export interface UnknownOutcome extends ReportBase {
  kind: 'unknown';
  status: string;
}

export type PredictionOutcome =
  | ProcessingOutcome
  | CompletedOutcome
  | UnsupportedOutcome
  | FailedOutcome
  | UnknownOutcome;

export interface ModelSummary {
  name: string;
  version: string;
  /** Allowed square sides in px, ascending (e.g. [256, 512, 1024]). */
  allowedSizes: number[];
  maxFileBytes: number;
  resultTtlHours: number;
}

export interface CropInfo {
  id: string;
  name: string;
}

export interface ConditionInfo {
  label: string;
  cropId: string;
  conditionId: string;
  isHealthy: boolean;
  name: string;
}

export interface ClassCatalog {
  version: string;
  crops: CropInfo[];
  conditions: ConditionInfo[];
}
