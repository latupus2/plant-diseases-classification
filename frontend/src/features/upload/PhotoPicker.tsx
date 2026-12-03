import AddPhotoAlternateOutlined from '@mui/icons-material/AddPhotoAlternateOutlined';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Typography from '@mui/material/Typography';
import { useRef, useState, type DragEvent } from 'react';
import { ACCEPTED_TYPES } from './loadImage';

interface PhotoPickerProps {
  onFile: (file: File) => void;
  disabled?: boolean;
}

/** "Choose photo" button plus a drop zone (drag-and-drop only matters on desktop). */
export function PhotoPicker({ onFile, disabled = false }: PhotoPickerProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);

  const handleDrop = (event: DragEvent) => {
    event.preventDefault();
    setDragging(false);
    const file = event.dataTransfer.files[0];
    if (file && !disabled) onFile(file);
  };

  return (
    <Box
      onDragOver={(event) => {
        event.preventDefault();
        if (!disabled) setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={handleDrop}
      data-testid="photo-dropzone"
      sx={{
        border: 2,
        borderStyle: 'dashed',
        borderColor: dragging ? 'primary.main' : 'divider',
        bgcolor: dragging ? 'action.hover' : 'transparent',
        borderRadius: 2,
        p: { xs: 3, sm: 5 },
        textAlign: 'center',
        transition: (theme) => theme.transitions.create(['border-color', 'background-color']),
      }}
    >
      <AddPhotoAlternateOutlined sx={{ fontSize: 48, color: 'text.secondary' }} />
      <Box sx={{ mt: 1 }}>
        <Button
          variant="contained"
          size="large"
          disabled={disabled}
          onClick={() => inputRef.current?.click()}
        >
          Choose photo
        </Button>
      </Box>
      <Typography
        variant="body2"
        color="text.secondary"
        sx={{ mt: 1.5, display: { xs: 'none', sm: 'block' } }}
      >
        or drop an image here
      </Typography>
      <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.5 }}>
        JPEG, PNG or WebP
      </Typography>
      <input
        ref={inputRef}
        type="file"
        accept={ACCEPTED_TYPES.join(',')}
        hidden
        data-testid="photo-input"
        onChange={(event) => {
          const file = event.target.files?.[0];
          // Reset so picking the same file again still fires onChange.
          event.target.value = '';
          if (file) onFile(file);
        }}
      />
    </Box>
  );
}
