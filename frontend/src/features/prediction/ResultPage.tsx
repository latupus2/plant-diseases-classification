import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { useState } from 'react';
import { Link as RouterLink, useLocation, useNavigate, useParams } from 'react-router';
import { Disclaimer } from '../../components/Disclaimer';
import { useHistoryEntry } from '../history/useHistory';
import { useRecordOutcome } from '../history/useRecordOutcome';
import type { ResultLocationState } from '../upload/UploadPage';
import { ResultOutcome } from './ResultOutcome';
import { usePredictionPolling } from './usePredictionPolling';
import { WaitingView } from './WaitingView';

export function ResultPage() {
  const { requestId = '' } = useParams();
  const location = useLocation();
  const previewUrl = (location.state as ResultLocationState | null)?.previewUrl;
  // key: a new request id starts with fresh polling and timeout state.
  return <ResultContent key={requestId} requestId={requestId} previewUrl={previewUrl} />;
}

function ResultContent({ requestId, previewUrl }: { requestId: string; previewUrl?: string }) {
  const navigate = useNavigate();
  const { state, retry } = usePredictionPolling(requestId);
  useRecordOutcome(requestId, state);
  // Right after an upload: the full-size photo (a blob URL). Opened from history or
  // after a reload (blob URLs don't survive one): the thumbnail saved in history.
  const thumbnail = useHistoryEntry(requestId)?.thumbnail ?? undefined;
  const [previewBroken, setPreviewBroken] = useState(false);
  const photoUrl = previewUrl && !previewBroken ? previewUrl : thumbnail;
  const waiting = state.phase === 'waiting';

  return (
    <Stack spacing={3}>
      <Card variant="outlined">
        <Stack direction={{ xs: 'column', sm: 'row' }}>
          {photoUrl && (
            <Box
              component="img"
              src={photoUrl}
              onError={photoUrl === previewUrl ? () => setPreviewBroken(true) : undefined}
              alt="The photo you sent"
              sx={{
                // Phone: a compact thumbnail so the result stays above the fold.
                width: { xs: 160, sm: 260 },
                alignSelf: { xs: 'center', sm: 'flex-start' },
                m: { xs: '16px 0 0', sm: 3 },
                mr: { sm: 0 },
                borderRadius: 2,
                aspectRatio: '1 / 1',
                objectFit: 'cover',
                flexShrink: 0,
                display: 'block',
              }}
            />
          )}
          <CardContent sx={{ flexGrow: 1, p: { xs: 2, sm: 3 } }}>
            {waiting ? (
              <WaitingView
                connectionProblem={state.connectionProblem}
                onCancel={() => void navigate('/')}
              />
            ) : (
              <ResultOutcome state={state} onRetry={retry} />
            )}
          </CardContent>
        </Stack>
      </Card>

      {!waiting && <Disclaimer />}

      {!waiting && (
        <Stack
          direction={{ xs: 'column', sm: 'row' }}
          spacing={2}
          sx={{ alignItems: { sm: 'center' } }}
        >
          <Button component={RouterLink} to="/" variant="contained" size="large">
            Check another leaf
          </Button>
          <Typography variant="caption" color="text.secondary" sx={{ wordBreak: 'break-all' }}>
            Request {requestId}
          </Typography>
        </Stack>
      )}
    </Stack>
  );
}
