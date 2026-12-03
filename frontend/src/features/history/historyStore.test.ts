import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  HISTORY_RETENTION_MS,
  HISTORY_STORAGE_KEY,
  MAX_HISTORY_ENTRIES,
  clearHistory,
  isExpired,
  readHistory,
  removeHistoryEntry,
  saveHistoryEntry,
  subscribeHistory,
  type HistoryEntry,
} from './historyStore';

const NOW = Date.parse('2026-11-20T12:00:00.000Z');
const HOUR = 3600 * 1000;

const entry = (id: string, ageMs = 0, extra: Partial<HistoryEntry> = {}): HistoryEntry => ({
  requestId: id,
  createdAt: new Date(NOW - ageMs).toISOString(),
  status: 'completed',
  label: 'tomato___late_blight',
  confidence: 0.92,
  isHealthy: false,
  thumbnail: 'data:image/jpeg;base64,AAAA',
  ...extra,
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe('historyStore', () => {
  it('saves entries newest first', () => {
    saveHistoryEntry(entry('old', 2 * HOUR), NOW);
    saveHistoryEntry(entry('new', HOUR), NOW);
    expect(readHistory().map((e) => e.requestId)).toEqual(['new', 'old']);
  });

  it('updates an entry by requestId and keeps its thumbnail', () => {
    saveHistoryEntry(
      entry('a', 0, { status: 'processing', label: null, confidence: null, isHealthy: null }),
      NOW,
    );
    saveHistoryEntry(entry('a', 0, { thumbnail: null }), NOW);
    const [saved] = readHistory();
    expect(readHistory()).toHaveLength(1);
    expect(saved?.status).toBe('completed');
    expect(saved?.thumbnail).toBe('data:image/jpeg;base64,AAAA');
  });

  it('caps the list and drops entries past retention', () => {
    saveHistoryEntry(entry('ancient', HISTORY_RETENTION_MS + HOUR), NOW);
    for (let i = 0; i < MAX_HISTORY_ENTRIES + 5; i += 1) {
      saveHistoryEntry(entry(`e${i}`, i * 1000), NOW);
    }
    const ids = readHistory().map((e) => e.requestId);
    expect(ids).toHaveLength(MAX_HISTORY_ENTRIES);
    expect(ids).not.toContain('ancient');
    expect(ids[0]).toBe('e0');
  });

  it('removes one entry and clears all', () => {
    saveHistoryEntry(entry('a'), NOW);
    saveHistoryEntry(entry('b'), NOW);
    removeHistoryEntry('a');
    expect(readHistory().map((e) => e.requestId)).toEqual(['b']);
    clearHistory();
    expect(readHistory()).toEqual([]);
    expect(localStorage.getItem(HISTORY_STORAGE_KEY)).toBeNull();
  });

  it('ignores corrupted storage and invalid entries', () => {
    localStorage.setItem(HISTORY_STORAGE_KEY, '{not json');
    expect(readHistory()).toEqual([]);
    localStorage.setItem(
      HISTORY_STORAGE_KEY,
      JSON.stringify([entry('ok'), { requestId: 'bad' }, null]),
    );
    expect(readHistory().map((e) => e.requestId)).toEqual(['ok']);
  });

  it('returns the same array while storage is unchanged', () => {
    saveHistoryEntry(entry('a'), NOW);
    expect(readHistory()).toBe(readHistory());
  });

  it('survives storage that throws', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('SecurityError');
    });
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('SecurityError');
    });
    expect(readHistory()).toEqual([]);
    expect(saveHistoryEntry(entry('a'), NOW)).toBe(false);
  });

  it('drops old thumbnails when the quota is exceeded', () => {
    saveHistoryEntry(entry('old', HOUR), NOW);
    const realSetItem = Storage.prototype.setItem;
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(function (
      this: Storage,
      key: string,
      value: string,
    ) {
      // Pretend only one thumbnail fits.
      if ((value.match(/data:image/g) ?? []).length > 1) throw new Error('QuotaExceededError');
      realSetItem.call(this, key, value);
    });
    expect(saveHistoryEntry(entry('new'), NOW)).toBe(true);
    const [newest, oldest] = readHistory();
    expect(newest?.thumbnail).not.toBeNull();
    expect(oldest?.thumbnail).toBeNull();
  });

  it('notifies subscribers on writes', () => {
    const listener = vi.fn();
    const unsubscribe = subscribeHistory(listener);
    saveHistoryEntry(entry('a'), NOW);
    removeHistoryEntry('a');
    unsubscribe();
    saveHistoryEntry(entry('b'), NOW);
    expect(listener).toHaveBeenCalledTimes(2);
  });

  it('marks entries older than the result TTL as expired', () => {
    expect(isExpired(entry('a', 23 * HOUR), NOW)).toBe(false);
    expect(isExpired(entry('a', 25 * HOUR), NOW)).toBe(true);
    expect(isExpired(entry('a', 2 * HOUR), NOW, 1)).toBe(true);
  });
});
