import { useSyncExternalStore } from 'react';
import {
  clearHistory,
  readHistory,
  removeHistoryEntry,
  subscribeHistory,
  type HistoryEntry,
} from './historyStore';

const emptyServerSnapshot: HistoryEntry[] = [];

/** History entries (newest first), live across tabs, plus remove/clear actions. */
export function useHistory() {
  const entries = useSyncExternalStore(subscribeHistory, readHistory, () => emptyServerSnapshot);
  return { entries, remove: removeHistoryEntry, clear: clearHistory };
}

/** The history entry of one request, or undefined if it isn't in history. */
export function useHistoryEntry(requestId: string): HistoryEntry | undefined {
  const { entries } = useHistory();
  return entries.find((entry) => entry.requestId === requestId);
}
