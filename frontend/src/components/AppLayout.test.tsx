import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { renderRoute } from '../../tests/test-utils';

describe('AppLayout', () => {
  it('renders the shell and the start page', () => {
    renderRoute('/');
    expect(screen.getByRole('link', { name: 'Plant Leaf Diagnosis' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Check a leaf' })).toBeInTheDocument();
  });

  it('toggles the color scheme', async () => {
    const { user } = renderRoute('/');
    await user.click(screen.getByRole('button', { name: 'Switch to dark theme' }));
    expect(screen.getByRole('button', { name: 'Switch to light theme' })).toBeInTheDocument();
  });

  it('shows the not-found page for unknown routes', () => {
    renderRoute('/does-not-exist');
    expect(screen.getByRole('heading', { name: 'Page not found' })).toBeInTheDocument();
  });
});
