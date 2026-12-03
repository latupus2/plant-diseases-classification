import InfoOutlined from '@mui/icons-material/InfoOutlined';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';

export const DISCLAIMER_TEXT =
  'This result is for reference only and does not replace a consultation with an agronomist.';

export function Disclaimer() {
  return (
    <Stack direction="row" spacing={1} sx={{ color: 'text.secondary', alignItems: 'flex-start' }}>
      <InfoOutlined fontSize="small" sx={{ mt: '2px' }} />
      <Typography variant="body2">{DISCLAIMER_TEXT}</Typography>
    </Stack>
  );
}
