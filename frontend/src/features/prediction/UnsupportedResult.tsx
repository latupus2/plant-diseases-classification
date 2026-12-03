import HelpOutlineOutlined from '@mui/icons-material/HelpOutlineOutlined';
import Link from '@mui/material/Link';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { Link as RouterLink } from 'react-router';
import type { UnsupportedOutcome } from '../../api/models';
import { TopKList } from './TopKList';

export function UnsupportedResult({ outcome }: { outcome: UnsupportedOutcome }) {
  return (
    <Stack spacing={2}>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
        <HelpOutlineOutlined color="warning" fontSize="large" />
        <Typography variant="h5" component="h1">
          Couldn't recognize this leaf
        </Typography>
      </Stack>
      <Typography>
        The photo may not show a leaf clearly, or the crop isn't one the model supports. Try another
        close-up photo of a single leaf.
      </Typography>
      {outcome.message && (
        <Typography variant="body2" color="text.secondary">
          Details: {outcome.message}
        </Typography>
      )}
      <Link component={RouterLink} to="/crops">
        See the list of supported crops
      </Link>
      <TopKList title="Closest matches" scores={outcome.topK} />
    </Stack>
  );
}
