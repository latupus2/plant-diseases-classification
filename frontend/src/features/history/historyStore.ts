// Client-side history (CLAUDE.md rule 9): a capped list in localStorage.
// Every storage access is wrapped in try/catch: private mode, disabled storage or
// a full quota must never break the app, history just stays empty.

export type HistoryStatus =
  | 'processing'
  | 'completed'
  | 'unsupported'
  | 'failed'
  /** The UI gave up polling (VITE_POLL_TIMEOUT_MS); the backend may still finish. */
  | 'timeout'
  | 'unknown';

export interface HistoryEntry {
  requestId: string;
  /** ISO time the photo was sent. */
  createdAt: string;
  status: HistoryStatus;
  /** Top label (`crop___condition`) for completed checks. */
  label: string | null;
  /** 0..1, for completed checks. */
  confidence: number | null;
  isHealthy: boolean | null;
  /** Small JPEG data URL without EXIF (see makeThumbnail.ts), or null. */
  thumbnail: string | null;
}

export const HISTORY_STORAGE_KEY = 'ml-ops-ui:history:v1';
export const MAX_HISTORY_ENTRIES = 50;
export const HISTORY_RETENTION_MS = 30 * 24 * 3600 * 1000;
/** ld-srv keeps a report for 24 h; after that GET /predictions/:id returns 404. */
export const DEFAULT_RESULT_TTL_HOURS = 24;

const STATUSES: readonly HistoryStatus[] = [
  'processing',
  'completed',
  'unsupported',
  'failed',
  'timeout',
  'unknown',
];

function isEntry(value: unknown): value is HistoryEntry {
  if (!value || typeof value !== 'object') return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.requestId === 'string' &&
    typeof v.createdAt === 'string' &&
    !Number.isNaN(Date.parse(v.createdAt)) &&
    STATUSES.includes(v.status as HistoryStatus) &&
    (v.label === null || typeof v.label === 'string') &&
    (v.confidence === null || typeof v.confidence === 'number') &&
    (v.isHealthy === null || typeof v.isHealthy === 'boolean') &&
    (v.thumbnail === null || typeof v.thumbnail === 'string')
  );
}

function parse(raw: string | null): HistoryEntry[] {
  if (!raw) return [];
  try {
    const data: unknown = JSON.parse(raw);
    return Array.isArray(data) ? data.filter(isEntry) : [];
  } catch {
    return [];
  }
}

function readRaw(): string | null {
  try {
    return localStorage.getItem(HISTORY_STORAGE_KEY);
  } catch {
    return null;
  }
}

const byNewest = (a: HistoryEntry, b: HistoryEntry) =>
  Date.parse(b.createdAt) - Date.parse(a.createdAt);

const listeners = new Set<() => void>();
const notify = () => listeners.forEach((listener) => listener());

/**
 * Write the list. If the quota is exceeded, drop thumbnails of the oldest entries,
 * then the oldest entries, until it fits. Returns false (storage untouched) if not even
 * the newest entry fits.
 */
function write(entries: HistoryEntry[]): boolean {
  let list = entries;
  for (;;) {
    try {
      if (list.length === 0) localStorage.removeItem(HISTORY_STORAGE_KEY);
      else localStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(list));
      notify();
      return true;
    } catch {
      const withThumb = list.findLastIndex((entry) => entry.thumbnail !== null);
      if (withThumb >= 0) {
        list = list.map((entry, i) => (i === withThumb ? { ...entry, thumbnail: null } : entry));
      } else if (list.length > 1) {
        list = list.slice(0, -1);
      } else {
        return false;
      }
    }
  }
}

/** Drop entries past the retention period and over the cap; newest first. */
export function pruneHistory(entries: HistoryEntry[], now = Date.now()): HistoryEntry[] {
  return entries
    .filter((entry) => now - Date.parse(entry.createdAt) <= HISTORY_RETENTION_MS)
    .sort(byNewest)
    .slice(0, MAX_HISTORY_ENTRIES);
}

let cachedRaw: string | null = null;
let cachedEntries: HistoryEntry[] = [];

/**
 * Stored entries, newest first. Returns the same array while storage is unchanged,
 * so it can be a useSyncExternalStore snapshot.
 */
export function readHistory(): HistoryEntry[] {
  const raw = readRaw();
  if (raw !== cachedRaw) {
    cachedRaw = raw;
    cachedEntries = parse(raw).sort(byNewest);
  }
  return cachedEntries;
}

/**
 * Add an entry or update the one with the same requestId (e.g. processing →
 * completed). Fields that are null in the update keep their stored value for the
 * thumbnail, so a status update doesn't need to carry the image again.
 */
export function saveHistoryEntry(entry: HistoryEntry, now = Date.now()): boolean {
  const current = parse(readRaw());
  const existing = current.find((e) => e.requestId === entry.requestId);
  const merged: HistoryEntry = existing
    ? { ...existing, ...entry, thumbnail: entry.thumbnail ?? existing.thumbnail }
    : entry;
  const rest = current.filter((e) => e.requestId !== entry.requestId);
  return write(pruneHistory([merged, ...rest], now));
}

/**
 * Change fields of an existing entry (e.g. the final status from the result page).
 * Does nothing if the entry isn't in history, so opening an old or foreign result
 * link doesn't add it. Returns true if an entry was updated.
 */
export function updateHistoryEntry(
  requestId: string,
  patch: Partial<Omit<HistoryEntry, 'requestId' | 'createdAt'>>,
): boolean {
  const current = parse(readRaw());
  const index = current.findIndex((e) => e.requestId === requestId);
  const existing = current[index];
  if (!existing) return false;
  const merged = { ...existing, ...patch };
  if (JSON.stringify(merged) === JSON.stringify(existing)) return true;
  return write(current.map((e, i) => (i === index ? merged : e)));
}

export function removeHistoryEntry(requestId: string): void {
  write(parse(readRaw()).filter((e) => e.requestId !== requestId));
}

export function clearHistory(): void {
  write([]);
}

/** True once the backend no longer has the report (older than its result TTL). */
export function isExpired(
  entry: HistoryEntry,
  now = Date.now(),
  resultTtlHours = DEFAULT_RESULT_TTL_HOURS,
): boolean {
  return now - Date.parse(entry.createdAt) > resultTtlHours * 3600 * 1000;
}

/** Subscribe to changes from this tab (writes above) and other tabs (`storage` event). */
export function subscribeHistory(listener: () => void): () => void {
  const onStorage = (event: StorageEvent) => {
    if (event.key === null || event.key === HISTORY_STORAGE_KEY) listener();
  };
  listeners.add(listener);
  window.addEventListener('storage', onStorage);
  return () => {
    listeners.delete(listener);
    window.removeEventListener('storage', onStorage);
  };
}
