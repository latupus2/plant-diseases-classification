import Button from '@mui/material/Button';
import Typography from '@mui/material/Typography';
import { CompletedResult } from './CompletedResult';
import { MessageResult } from './MessageResult';
import { UnsupportedResult } from './UnsupportedResult';
import type { PollingState } from './usePredictionPolling';

export function ResultOutcome({ state, onRetry }: { state: PollingState; onRetry: () => void }) {
  switch (state.phase) {
    case 'waiting':
      return null;
    case 'timed_out':
      return (
        <MessageResult
          severity="warning"
          title="Service is busy, try again later"
          action={
            <Button color="inherit" size="small" onClick={onRetry}>
              Check again
            </Button>
          }
        >
          The result didn't arrive in time. It may still be ready later.
        </MessageResult>
      );
    case 'not_found':
      return (
        <MessageResult severity="info" title="Result not available">
          This result doesn't exist or has expired. Results are kept for a limited time.
        </MessageResult>
      );
    case 'done':
      switch (state.outcome.kind) {
        case 'completed':
          return <CompletedResult outcome={state.outcome} />;
        case 'unsupported':
          return <UnsupportedResult outcome={state.outcome} />;
        case 'failed':
          return (
            <MessageResult severity="error" title="The analysis failed">
              Something went wrong while analyzing the photo. Try again with another photo.
              {state.outcome.message && (
                <Typography variant="body2" sx={{ mt: 1 }}>
                  Details: {state.outcome.message}
                </Typography>
              )}
            </MessageResult>
          );
        case 'unknown':
          return (
            <MessageResult severity="error" title="Something went wrong">
              The server returned an unexpected response. Try again later.
            </MessageResult>
          );
      }
  }
}
