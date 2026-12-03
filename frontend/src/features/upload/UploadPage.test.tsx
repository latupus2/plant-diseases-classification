import { fireEvent, screen, waitFor } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import { useEffect } from 'react';
import type { Area } from 'react-easy-crop';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { errorBodies } from '../../../tests/mocks/fixtures';
import { server } from '../../../tests/mocks/server';
import { renderRoute } from '../../../tests/test-utils';
import { exportCrop } from '../crop/exportCrop';
import { readHistory } from '../history/historyStore';
import { loadImage } from './loadImage';

// jsdom can't decode images or draw on canvas: replace the browser-only modules.
vi.mock('./loadImage', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./loadImage')>()),
  loadImage: vi.fn(),
}));
vi.mock('../crop/exportCrop', () => ({ exportCrop: vi.fn() }));
vi.mock('../history/makeThumbnail', () => ({
  makeThumbnail: vi.fn(() => Promise.resolve('data:image/jpeg;base64,THUMB')),
}));

// The real cropper measures the DOM; the stub reports a fixed crop area once.
const cropArea = vi.hoisted(() => ({ current: { x: 0, y: 0, width: 800, height: 800 } }));
vi.mock('react-easy-crop', () => ({
  default: function CropperStub({
    onCropComplete,
  }: {
    onCropComplete: (area: Area, pixels: Area) => void;
  }) {
    useEffect(() => {
      onCropComplete(cropArea.current, cropArea.current);
    }, [onCropComplete]);
    return <div data-testid="cropper" />;
  },
}));

const jpeg = new Blob([new Uint8Array([0xff, 0xd8, 0xff])], { type: 'image/jpeg' });
const photo = (name = 'leaf.jpg', type = 'image/jpeg') => new File(['x'], name, { type });

beforeEach(() => {
  cropArea.current = { x: 0, y: 0, width: 800, height: 800 };
  vi.mocked(loadImage).mockResolvedValue({ url: 'blob:photo', width: 1200, height: 800 });
  vi.mocked(exportCrop).mockResolvedValue(jpeg);
  URL.createObjectURL = vi.fn(() => 'blob:preview');
  URL.revokeObjectURL = vi.fn();
});

async function pickPhoto(file = photo()) {
  const view = renderRoute('/');
  await screen.findByRole('button', { name: 'Choose photo' });
  await view.user.upload(screen.getByTestId('photo-input'), file);
  return view;
}

describe('UploadPage', () => {
  it('shows photo tips and the picker', async () => {
    renderRoute('/');
    expect(await screen.findByRole('heading', { name: 'How to take a good photo' })).toBeVisible();
    expect(screen.getByRole('button', { name: 'Choose photo' })).toBeEnabled();
  });

  it('crops, exports at the largest allowed size and opens the result page', async () => {
    const { user, router } = await pickPhoto();
    expect(await screen.findByTestId('cropper')).toBeInTheDocument();
    expect(screen.getByText('The selection will be sent as a 512×512 px JPEG.')).toBeVisible();

    await user.click(screen.getByRole('button', { name: 'Analyze' }));

    await waitFor(() =>
      expect(router.state.location.pathname).toMatch(/^\/result\/[0-9a-f-]{36}$/),
    );
    expect(exportCrop).toHaveBeenCalledWith('blob:photo', cropArea.current, 512);
    expect(router.state.location.state).toEqual({ previewUrl: 'blob:preview' });
  });

  it('saves the check to history as processing, with a thumbnail', async () => {
    const { user, router } = await pickPhoto();
    await user.click(await screen.findByRole('button', { name: 'Analyze' }));
    await waitFor(() => expect(router.state.location.pathname).toMatch(/^\/result\//));
    const requestId = router.state.location.pathname.split('/').pop();
    expect(readHistory()).toEqual([
      {
        requestId,
        createdAt: expect.any(String),
        status: 'processing',
        label: null,
        confidence: null,
        isHealthy: null,
        thumbnail: 'data:image/jpeg;base64,THUMB',
      },
    ]);
  });

  it('disables Analyze when the selection is below the smallest size', async () => {
    cropArea.current = { x: 0, y: 0, width: 200, height: 200 };
    await pickPhoto();
    expect(await screen.findByText(/at least 256×256 px is needed/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Analyze' })).toBeDisabled();
  });

  it('accepts a dropped photo', async () => {
    renderRoute('/');
    fireEvent.drop(await screen.findByTestId('photo-dropzone'), {
      dataTransfer: { files: [photo()] },
    });
    expect(await screen.findByTestId('cropper')).toBeInTheDocument();
  });

  it('rejects unsupported file types before decoding', async () => {
    renderRoute('/');
    fireEvent.drop(await screen.findByTestId('photo-dropzone'), {
      dataTransfer: { files: [photo('leaf.gif', 'image/gif')] },
    });
    expect(await screen.findByText(/file type is not supported/)).toBeInTheDocument();
    expect(loadImage).not.toHaveBeenCalled();
  });

  it('explains when a photo cannot be decoded', async () => {
    vi.mocked(loadImage).mockRejectedValue(new Error('decode'));
    await pickPhoto();
    expect(await screen.findByText(/couldn't be opened/)).toBeInTheDocument();
  });

  it('rejects photos smaller than the smallest allowed size', async () => {
    vi.mocked(loadImage).mockResolvedValue({ url: 'blob:small', width: 300, height: 200 });
    await pickPhoto();
    expect(await screen.findByText(/too small \(300×200 px\)/)).toBeInTheDocument();
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:small');
    expect(screen.queryByTestId('cropper')).not.toBeInTheDocument();
  });

  it('goes back to the picker with "Choose another photo"', async () => {
    const { user } = await pickPhoto();
    await user.click(await screen.findByRole('button', { name: 'Choose another photo' }));
    expect(screen.getByRole('button', { name: 'Choose photo' })).toBeInTheDocument();
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:photo');
  });

  it('shows the backend reason when the upload is rejected', async () => {
    server.use(
      http.post('/api/v1/predictions', () =>
        HttpResponse.json(errorBodies.badSize, { status: 400 }),
      ),
    );
    const { user } = await pickPhoto();
    await user.click(await screen.findByRole('button', { name: 'Analyze' }));
    expect(
      await screen.findByText(`The photo was rejected: ${errorBodies.badSize.error}`),
    ).toBeInTheDocument();
    expect(readHistory()).toEqual([]);
  });

  it('says the service is busy on 503', async () => {
    server.use(
      http.post('/api/v1/predictions', () =>
        HttpResponse.json(errorBodies.unavailable, { status: 503 }),
      ),
    );
    const { user } = await pickPhoto();
    await user.click(await screen.findByRole('button', { name: 'Analyze' }));
    expect(
      await screen.findByText('The service is busy right now. Try again later.'),
    ).toBeInTheDocument();
  });

  it('shows an error with retry when /model fails', async () => {
    server.use(
      http.get('/api/v1/model', () => HttpResponse.json(errorBodies.unavailable, { status: 503 })),
    );
    renderRoute('/');
    expect(await screen.findByRole('button', { name: 'Retry' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Choose photo' })).not.toBeInTheDocument();
  });
});
