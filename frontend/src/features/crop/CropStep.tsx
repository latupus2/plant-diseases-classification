import ZoomInOutlined from '@mui/icons-material/ZoomInOutlined';
import ZoomOutOutlined from '@mui/icons-material/ZoomOutOutlined';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Slider from '@mui/material/Slider';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { useState } from 'react';
import Cropper, { type Area, type Point } from 'react-easy-crop';
import type { PixelArea } from './exportCrop';
import { maxZoomFor, pickTargetSize } from './pickTargetSize';

export interface CropSelection {
  area: PixelArea;
  targetSize: number;
}

interface CropStepProps {
  imageUrl: string;
  imageWidth: number;
  imageHeight: number;
  /** Allowed square sides from /model, ascending. */
  allowedSizes: number[];
  busy: boolean;
  onAnalyze: (selection: CropSelection) => void;
  onCancel: () => void;
}

export function CropStep({
  imageUrl,
  imageWidth,
  imageHeight,
  allowedSizes,
  busy,
  onAnalyze,
  onCancel,
}: CropStepProps) {
  const [crop, setCrop] = useState<Point>({ x: 0, y: 0 });
  const [zoom, setZoom] = useState(1);
  const [area, setArea] = useState<Area | null>(null);

  const maxZoom = maxZoomFor(Math.min(imageWidth, imageHeight), allowedSizes);
  const cropSide = area ? Math.floor(Math.min(area.width, area.height)) : 0;
  const targetSize = area ? pickTargetSize(cropSide, allowedSizes) : null;
  const smallest = allowedSizes[0];

  return (
    <Stack spacing={2}>
      <Typography variant="body1">Move and zoom so the leaf fills the square.</Typography>

      <Box
        sx={{
          position: 'relative',
          width: '100%',
          height: { xs: 320, sm: 420 },
          bgcolor: 'grey.900',
          borderRadius: 2,
          overflow: 'hidden',
        }}
      >
        <Cropper
          image={imageUrl}
          crop={crop}
          zoom={zoom}
          aspect={1}
          minZoom={1}
          maxZoom={maxZoom}
          onCropChange={setCrop}
          onZoomChange={setZoom}
          onCropComplete={(_, pixels) => setArea(pixels)}
          showGrid
        />
      </Box>

      {maxZoom > 1 && (
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center', px: 1 }}>
          <ZoomOutOutlined color="action" />
          <Slider
            aria-label="Zoom"
            value={zoom}
            min={1}
            max={maxZoom}
            step={0.01}
            onChange={(_, value) => setZoom(value)}
          />
          <ZoomInOutlined color="action" />
        </Stack>
      )}

      {area && targetSize === null && (
        <Alert severity="warning">
          The selected area is {cropSide}×{cropSide} px, but at least {smallest}×{smallest} px is
          needed. Zoom out or choose a larger photo.
        </Alert>
      )}
      {targetSize !== null && (
        <Typography variant="body2" color="text.secondary">
          The selection will be sent as a {targetSize}×{targetSize} px JPEG.
        </Typography>
      )}

      <Stack
        direction={{ xs: 'column-reverse', sm: 'row' }}
        spacing={1.5}
        sx={{ justifyContent: 'flex-end' }}
      >
        <Button onClick={onCancel} disabled={busy}>
          Choose another photo
        </Button>
        <Button
          variant="contained"
          size="large"
          loading={busy}
          disabled={!area || targetSize === null}
          onClick={() => area && targetSize !== null && onAnalyze({ area, targetSize })}
        >
          Analyze
        </Button>
      </Stack>
    </Stack>
  );
}
