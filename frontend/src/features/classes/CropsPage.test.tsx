import { screen, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';
import { server } from '../../../tests/mocks/server';
import { renderRoute } from '../../../tests/test-utils';

describe('CropsPage', () => {
  it('lists crops with their conditions from /classes', async () => {
    renderRoute('/crops');
    const tomato = await screen.findByRole('heading', { name: 'Tomato' });
    const card = tomato.closest('li')!;
    expect(within(card).getByText('Late Blight')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Potato' })).toBeInTheDocument();
  });

  it('filters by crop or condition name', async () => {
    const { user } = renderRoute('/crops');
    await screen.findByRole('heading', { name: 'Tomato' });
    await user.type(screen.getByLabelText('Search crops or conditions'), 'black');
    expect(screen.queryByRole('heading', { name: 'Tomato' })).not.toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Grape' })).toBeInTheDocument();

    await user.clear(screen.getByLabelText('Search crops or conditions'));
    await user.type(screen.getByLabelText('Search crops or conditions'), 'zzz');
    expect(screen.getByText('Nothing matches “zzz”.')).toBeInTheDocument();
  });

  it('shows an error when /classes fails', async () => {
    server.use(
      http.get('/api/v1/classes', () =>
        HttpResponse.json({ error: 'service is temporarily unavailable' }, { status: 503 }),
      ),
    );
    renderRoute('/crops');
    expect(
      await screen.findByText("Couldn't load the list of supported crops."),
    ).toBeInTheDocument();
  });

  it('shows the model version in the footer', async () => {
    renderRoute('/crops');
    expect(await screen.findByText('Model resnet50_twohead v2026.2')).toBeInTheDocument();
  });
});
