import { apiRequest } from './client';
import type { ClassCatalog, ModelSummary } from './models';
import type { ClassesCatalog, ModelInfo } from './types';

const SIZE_RE = /^(\d+)x(\d+)$/;

/** "512x512" → 512. Non-square or malformed entries are dropped. */
export function parseSquareSizes(sizes: string[]): number[] {
  const sides = sizes.flatMap((size) => {
    const match = SIZE_RE.exec(size.trim());
    if (!match || match[1] !== match[2]) return [];
    const side = Number(match[1]);
    return side > 0 ? [side] : [];
  });
  return [...new Set(sides)].sort((a, b) => a - b);
}

/** Map ``/model`` DTO to the UI model summary. */
export function toModelSummary(dto: ModelInfo): ModelSummary {
  return {
    name: dto.name,
    version: dto.version,
    allowedSizes: parseSquareSizes(dto.input.sizes),
    maxFileBytes: dto.input.max_file_size_mb * 1024 * 1024,
    resultTtlHours: dto.result_ttl_hours,
  };
}

/** Map ``/classes`` DTO to the UI class catalog. */
export function toClassCatalog(dto: ClassesCatalog): ClassCatalog {
  return {
    version: dto.version,
    crops: dto.crops.map((crop) => ({ id: crop.id, name: crop.name_en })),
    conditions: dto.conditions.map((condition) => ({
      label: condition.label,
      cropId: condition.crop_id,
      conditionId: condition.condition_id,
      isHealthy: condition.is_healthy,
      name: condition.name_en,
    })),
  };
}

/** Fetch and map the model summary. */
export async function fetchModelSummary(signal?: AbortSignal): Promise<ModelSummary> {
  return toModelSummary(await apiRequest<ModelInfo>('/api/v1/model', { signal }));
}

/** Fetch and map the crop/condition catalog. */
export async function fetchClassCatalog(signal?: AbortSignal): Promise<ClassCatalog> {
  return toClassCatalog(await apiRequest<ClassesCatalog>('/api/v1/classes', { signal }));
}
