import { screen, waitForElementToBeRemoved, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { renderRoute } from '../../../tests/test-utils';
import {
  HISTORY_STORAGE_KEY,
  readHistory,
  saveHistoryEntry,
  type HistoryEntry,
} from './historyStore';

const HOUR = 3600 * 1000;

const entry = (id: string, ageMs: number, extra: Partial<HistoryEntry> = {}): HistoryEntry => ({
  requestId: id,
  createdAt: new Date(Date.now() - ageMs).toISOString(),
  status: 'completed',
  label: 'tomato___late_blight',
  confidence: 0.924,
  isHealthy: false,
  thumbnail: 'data:image/jpeg;base64,AAAA',
  ...extra,
});

const rows = () => screen.getAllByRole('listitem');

describe('HistoryPage', () => {
  it('is reachable from the main navigation', async () => {
    const { user, router } = renderRoute('/');
    await user.click(screen.getByRole('link', { name: 'History' }));
    expect(router.state.location.pathname).toBe('/history');
    expect(screen.getByRole('heading', { name: 'History' })).toBeInTheDocument();
  });

  it('shows an empty state with a way to start a check', () => {
    renderRoute('/history');
    expect(screen.getByText('No checks yet.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Check a leaf' })).toHaveAttribute('href', '/');
    expect(screen.queryByRole('button', { name: 'Clear history' })).not.toBeInTheDocument();
  });

  it('shows a completed check with names from /classes, percent, health and thumbnail', async () => {
    saveHistoryEntry(entry('a', HOUR));
    const { container } = renderRoute('/history');
    const row = rows()[0]!;
    expect(await within(row).findByText('Likely Tomato · Late Blight')).toBeInTheDocument();
    expect(within(row).getByText('Confidence 92%')).toBeInTheDocument();
    expect(within(row).getByText('Disease')).toBeInTheDocument();
    expect(within(row).queryByText('Expired')).not.toBeInTheDocument();
    expect(container.querySelector('main img')).toHaveAttribute(
      'src',
      'data:image/jpeg;base64,AAAA',
    );
  });

  it('marks healthy checks and shows raw ids for unknown labels', async () => {
    saveHistoryEntry(entry('a', HOUR, { label: 'tomato___healthy', isHealthy: true }));
    saveHistoryEntry(entry('b', 2 * HOUR, { label: 'cactus___spots' }));
    renderRoute('/history');
    expect(await screen.findByText('Likely Tomato · Healthy')).toBeInTheDocument();
    expect(screen.getByText('Healthy')).toBeInTheDocument();
    expect(screen.getByText('Likely cactus · spots')).toBeInTheDocument();
  });

  it.each([
    ['unsupported', 'Not a supported leaf'],
    ['failed', 'Check failed'],
    ['processing', 'Still processing'],
    ['timeout', 'Service was busy'],
    ['unknown', 'Unknown result'],
  ] as const)('shows the %s status without a confidence', (status, text) => {
    saveHistoryEntry(entry('a', HOUR, { status, label: null, confidence: null, isHealthy: null }));
    renderRoute('/history');
    expect(screen.getByText(text)).toBeInTheDocument();
    expect(screen.queryByText(/Confidence/)).not.toBeInTheDocument();
  });

  it('links fresh checks to their result and marks old ones expired, newest first', () => {
    saveHistoryEntry(entry('old', 30 * HOUR, { status: 'failed' }));
    saveHistoryEntry(entry('new', HOUR));
    renderRoute('/history');
    const [first, second] = rows();
    expect(within(first!).getByRole('link')).toHaveAttribute('href', '/result/new');
    expect(within(first!).queryByText('Expired')).not.toBeInTheDocument();
    expect(within(second!).getByText('Check failed')).toBeInTheDocument();
    expect(within(second!).getByText('Expired')).toBeInTheDocument();
    expect(within(second!).queryByRole('link')).not.toBeInTheDocument();
  });

  it('opens the result page from a row', async () => {
    saveHistoryEntry(entry('5f6a7b8c-9d0e-4f1a-8b2c-3d4e5f6a7b8c', HOUR));
    const { user, router } = renderRoute('/history');
    await user.click(within(rows()[0]!).getByRole('link'));
    expect(router.state.location.pathname).toBe('/result/5f6a7b8c-9d0e-4f1a-8b2c-3d4e5f6a7b8c');
  });

  it('shows a placeholder when there is no thumbnail', () => {
    saveHistoryEntry(entry('a', HOUR, { thumbnail: null }));
    const { container } = renderRoute('/history');
    expect(container.querySelector('main img')).toBeNull();
    expect(screen.getByTestId('ImageOutlinedIcon')).toBeInTheDocument();
  });

  it('deletes a single entry', async () => {
    saveHistoryEntry(entry('a', HOUR, { status: 'failed' }));
    saveHistoryEntry(entry('b', 2 * HOUR));
    const { user } = renderRoute('/history');
    await user.click(within(rows()[0]!).getByRole('button', { name: /^Delete check from / }));
    expect(screen.queryByText('Check failed')).not.toBeInTheDocument();
    expect(rows()).toHaveLength(1);
    expect(readHistory().map((e) => e.requestId)).toEqual(['b']);
  });

  it('clears the history after confirmation', async () => {
    saveHistoryEntry(entry('a', HOUR));
    const { user } = renderRoute('/history');
    await user.click(screen.getByRole('button', { name: 'Clear history' }));
    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    await waitForElementToBeRemoved(() => screen.queryByRole('dialog'));
    expect(rows()).toHaveLength(1);

    await user.click(screen.getByRole('button', { name: 'Clear history' }));
    await user.click(screen.getByRole('button', { name: 'Clear' }));
    expect(await screen.findByText('No checks yet.')).toBeInTheDocument();
    expect(localStorage.getItem(HISTORY_STORAGE_KEY)).toBeNull();
  });

  it('renders the empty state when storage is corrupted', () => {
    localStorage.setItem(HISTORY_STORAGE_KEY, 'garbage');
    renderRoute('/history');
    expect(screen.getByText('No checks yet.')).toBeInTheDocument();
  });
});
