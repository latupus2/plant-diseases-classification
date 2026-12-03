import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';
import CircularProgress from '@mui/material/CircularProgress';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router';
import { useModelSummary, useSubmitPrediction } from '../../api/queries';
import { CropStep, type CropSelection } from '../crop/CropStep';
import { exportCrop } from '../crop/exportCrop';
import { saveHistoryEntry } from '../history/historyStore';
import { makeThumbnail } from '../history/makeThumbnail';
import { describeError } from './describeError';
import { isAcceptedImageFile, loadImage, type LoadedImage } from './loadImage';
import { PhotoPicker } from './PhotoPicker';
import { PhotoTips } from './PhotoTips';

/** Passed to the result page so it can show the photo that was sent. */
export interface ResultLocationState {
  previewUrl?: string;
}

export function UploadPage() {
  const navigate = useNavigate();
  const model = useModelSummary();
  const submit = useSubmitPrediction();

  const [image, setImage] = useState<LoadedImage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);

  // Revoke the original photo's object URL when it is replaced or the page unmounts.
  const imageUrlRef = useRef<string | null>(null);
  const replaceImage = (next: LoadedImage | null) => {
    if (imageUrlRef.current) URL.revokeObjectURL(imageUrlRef.current);
    imageUrlRef.current = next?.url ?? null;
    setImage(next);
  };
  useEffect(
    () => () => {
      if (imageUrlRef.current) URL.revokeObjectURL(imageUrlRef.current);
      imageUrlRef.current = null;
    },
    [],
  );

  const smallest = model.data?.allowedSizes[0];

  const handleFile = async (file: File) => {
    setError(null);
    if (!isAcceptedImageFile(file)) {
      setError('This file type is not supported. Choose a JPEG, PNG or WebP photo.');
      return;
    }
    let loaded: LoadedImage;
    try {
      loaded = await loadImage(file);
    } catch {
      setError(
        "This photo couldn't be opened. Choose a JPEG, PNG or WebP photo (HEIC photos from an iPhone may need converting).",
      );
      return;
    }
    if (smallest !== undefined && Math.min(loaded.width, loaded.height) < smallest) {
      URL.revokeObjectURL(loaded.url);
      setError(
        `This photo is too small (${loaded.width}×${loaded.height} px). The shorter side must be at least ${smallest} px.`,
      );
      return;
    }
    replaceImage(loaded);
  };

  const handleAnalyze = async ({ area, targetSize }: CropSelection) => {
    if (!image || !model.data) return;
    setError(null);
    setExporting(true);
    try {
      const jpeg = await exportCrop(image.url, area, targetSize);
      if (jpeg.size > model.data.maxFileBytes) {
        setError('The prepared photo is larger than the server accepts. Try a smaller selection.');
        return;
      }
      const requestId = await submit.mutateAsync(jpeg);
      // Saved before navigating, so the result page only ever updates this entry.
      saveHistoryEntry({
        requestId,
        createdAt: new Date().toISOString(),
        status: 'processing',
        label: null,
        confidence: null,
        isHealthy: null,
        thumbnail: await makeThumbnail(jpeg),
      });
      const state: ResultLocationState = { previewUrl: URL.createObjectURL(jpeg) };
      navigate(`/result/${requestId}`, { state });
    } catch (err) {
      setError(describeError(err));
    } finally {
      setExporting(false);
    }
  };

  return (
    <Stack spacing={3}>
      <div>
        <Typography variant="h5" component="h1" gutterBottom>
          Check a leaf
        </Typography>
        <Typography color="text.secondary">
          Pick a photo of a leaf to find out the crop, whether it's healthy, and the likely disease.
        </Typography>
      </div>

      {error && (
        <Alert severity="error" onClose={() => setError(null)}>
          {error}
        </Alert>
      )}

      {model.isPending && <CircularProgress aria-label="Loading" sx={{ alignSelf: 'center' }} />}

      {model.isError && (
        <Alert
          severity="error"
          action={
            <Button color="inherit" size="small" onClick={() => void model.refetch()}>
              Retry
            </Button>
          }
        >
          {describeError(model.error)}
        </Alert>
      )}

      {model.data && model.data.allowedSizes.length === 0 && (
        <Alert severity="error">The server didn't report any accepted image sizes.</Alert>
      )}

      {model.data && model.data.allowedSizes.length > 0 && !image && (
        <>
          <PhotoTips />
          <PhotoPicker onFile={(file) => void handleFile(file)} />
        </>
      )}

      {model.data && image && (
        <CropStep
          imageUrl={image.url}
          imageWidth={image.width}
          imageHeight={image.height}
          allowedSizes={model.data.allowedSizes}
          busy={exporting || submit.isPending}
          onAnalyze={(selection) => void handleAnalyze(selection)}
          onCancel={() => {
            setError(null);
            replaceImage(null);
          }}
        />
      )}
    </Stack>
  );
}
