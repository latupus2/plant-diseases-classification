import { describe, expect, it } from 'vitest';
import type { PredictionAccepted, PredictionReport } from '../../src/api/types';
import { POLLS_BEFORE_RESULT } from '../mocks/handlers';

// Uses raw fetch on purpose: this checks the mock backend itself, not app code.
const origin = '';

describe('MSW mock of ld-srv', () => {
  it('rejects an upload without the "file" field', async () => {
    const res = await fetch(`${origin}/api/v1/predictions`, {
      method: 'POST',
      body: new FormData(),
    });
    expect(res.status).toBe(400);
  });

  it('goes processing → completed for an accepted upload', async () => {
    const form = new FormData();
    form.append(
      'file',
      new File([new Uint8Array([0xff, 0xd8])], 'leaf.jpg', { type: 'image/jpeg' }),
    );
    const accepted = (await (
      await fetch(`${origin}/api/v1/predictions`, { method: 'POST', body: form })
    ).json()) as PredictionAccepted;

    const statuses: string[] = [];
    for (let i = 0; i <= POLLS_BEFORE_RESULT; i++) {
      const report = (await (
        await fetch(`${origin}${accepted.report_url}`)
      ).json()) as PredictionReport;
      statuses.push(report.status);
    }
    expect(statuses).toEqual([...Array(POLLS_BEFORE_RESULT).fill('processing'), 'completed']);
  });

  it('returns 404 for an unknown request id', async () => {
    const res = await fetch(`${origin}/api/v1/predictions/00000000-0000-0000-0000-000000000000`);
    expect(res.status).toBe(404);
  });
});
