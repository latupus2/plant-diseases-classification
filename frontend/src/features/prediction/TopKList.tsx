import Box from '@mui/material/Box';
import LinearProgress from '@mui/material/LinearProgress';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import type { ScoredLabel } from '../../api/models';
import { useNameLookup } from '../classes/useNameLookup';
import { formatPercent } from './format';

interface TopKListProps {
  title: string;
  scores: ScoredLabel[];
}

export function TopKList({ title, scores }: TopKListProps) {
  const names = useNameLookup();
  if (scores.length === 0) return null;

  return (
    <Box component="section" aria-label={title}>
      <Typography variant="subtitle2" component="h2" gutterBottom>
        {title}
      </Typography>
      <Stack component="ol" spacing={1.5} sx={{ listStyle: 'none', p: 0, m: 0 }}>
        {scores.map(({ label, confidence }) => {
          const percent = formatPercent(confidence);
          return (
            <li key={label}>
              <Stack direction="row" spacing={2} sx={{ justifyContent: 'space-between' }}>
                <Typography variant="body2">{names.labelName(label)}</Typography>
                <Typography variant="body2" color="text.secondary">
                  {percent}
                </Typography>
              </Stack>
              <LinearProgress
                variant="determinate"
                value={Math.round(confidence * 100)}
                aria-label={`${names.labelName(label)}: ${percent}`}
                sx={{ mt: 0.5, height: 6, borderRadius: 3 }}
              />
            </li>
          );
        })}
      </Stack>
    </Box>
  );
}
