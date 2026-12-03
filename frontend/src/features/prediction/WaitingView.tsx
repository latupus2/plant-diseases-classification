import Button from '@mui/material/Button';
import CircularProgress from '@mui/material/CircularProgress';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';

interface WaitingViewProps {
  connectionProblem: boolean;
  onCancel: () => void;
}

export function WaitingView({ connectionProblem, onCancel }: WaitingViewProps) {
  return (
    <Stack spacing={2} sx={{ alignItems: 'center', textAlign: 'center', py: 2 }}>
      <CircularProgress aria-label="Analyzing" />
      <Typography variant="h6" component="h1">
        Analyzing your photo…
      </Typography>
      <Typography variant="body2" color="text.secondary" aria-live="polite">
        {connectionProblem
          ? 'Connection problem, still trying…'
          : 'This usually takes a few seconds.'}
      </Typography>
      <Button onClick={onCancel}>Cancel</Button>
    </Stack>
  );
}
