import type { ClassCatalog, ConditionInfo } from '../../api/models';

export interface NameLookup {
  /** Crop name by crop id; the raw id when unknown. */
  cropName: (cropId: string) => string;
  /** Condition name by full label (`crop___condition`); the raw condition id when unknown. */
  conditionName: (label: string) => string;
  /** "Tomato · Late blight" for a label; raw parts when unknown. */
  labelName: (label: string) => string;
  condition: (label: string) => ConditionInfo | undefined;
}

const LABEL_SEPARATOR = '___';

function splitLabel(label: string): { cropId: string; conditionId: string } {
  const index = label.indexOf(LABEL_SEPARATOR);
  if (index < 0) return { cropId: label, conditionId: label };
  return {
    cropId: label.slice(0, index),
    conditionId: label.slice(index + LABEL_SEPARATOR.length),
  };
}

/** Name lookups from /classes. Works without a catalog (still loading/failed): raw ids. */
export function createNameLookup(catalog: ClassCatalog | undefined): NameLookup {
  const crops = new Map(catalog?.crops.map((crop) => [crop.id, crop.name]));
  const conditions = new Map(catalog?.conditions.map((c) => [c.label, c]));

  const cropName = (cropId: string) => crops.get(cropId) ?? cropId;
  const conditionName = (label: string) =>
    conditions.get(label)?.name ?? splitLabel(label).conditionId;

  return {
    cropName,
    conditionName,
    labelName: (label) => {
      const known = conditions.get(label);
      const cropId = known?.cropId ?? splitLabel(label).cropId;
      return `${cropName(cropId)} · ${conditionName(label)}`;
    },
    condition: (label) => conditions.get(label),
  };
}
