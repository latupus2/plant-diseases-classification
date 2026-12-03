import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import { useModelSummary } from '../api/queries';

export function ModelFooter() {
  const { data } = useModelSummary();

  return (
    <Box component="footer" sx={{ py: 2, textAlign: 'center', color: 'text.secondary' }}>
      <Typography variant="caption">
        {data ? `Model ${data.name} v${data.version}` : 'ml-ops-ui'}
      </Typography>
    </Box>
  );
}
