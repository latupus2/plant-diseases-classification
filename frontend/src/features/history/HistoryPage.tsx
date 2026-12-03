import DeleteOutlineIcon from '@mui/icons-material/DeleteOutlined';
import ImageOutlinedIcon from '@mui/icons-material/ImageOutlined';
import Avatar from '@mui/material/Avatar';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Chip from '@mui/material/Chip';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogContentText from '@mui/material/DialogContentText';
import DialogTitle from '@mui/material/DialogTitle';
import IconButton from '@mui/material/IconButton';
import List from '@mui/material/List';
import ListItem from '@mui/material/ListItem';
import ListItemAvatar from '@mui/material/ListItemAvatar';
import ListItemButton from '@mui/material/ListItemButton';
import ListItemText from '@mui/material/ListItemText';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { useState, type ReactNode } from 'react';
import { Link as RouterLink } from 'react-router';
import { useNameLookup } from '../classes/useNameLookup';
import { formatPercent } from '../prediction/format';
import { HISTORY_RETENTION_MS, isExpired, type HistoryEntry } from './historyStore';
import { useHistory } from './useHistory';

const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });
const formatDate = (iso: string) => dateFormat.format(new Date(iso));

function describe(entry: HistoryEntry, labelName: (label: string) => string): string {
  switch (entry.status) {
    case 'completed':
      return entry.label ? `Likely ${labelName(entry.label)}` : 'Result received';
    case 'unsupported':
      return 'Not a supported leaf';
    case 'failed':
      return 'Check failed';
    case 'processing':
      return 'Still processing';
    case 'timeout':
      return 'Service was busy';
    default:
      return 'Unknown result';
  }
}

export function HistoryPage() {
  const { entries, remove, clear } = useHistory();
  const { labelName } = useNameLookup();
  const [confirmClear, setConfirmClear] = useState(false);
  // Page-open time: expiry badges don't need to tick while the page is open.
  const [now] = useState(() => Date.now());
  const visible = entries.filter((e) => now - Date.parse(e.createdAt) <= HISTORY_RETENTION_MS);

  return (
    <Stack spacing={2}>
      <Stack direction="row" sx={{ alignItems: 'center', justifyContent: 'space-between' }}>
        <Typography variant="h5" component="h1">
          History
        </Typography>
        {visible.length > 0 && (
          <Button color="error" onClick={() => setConfirmClear(true)}>
            Clear history
          </Button>
        )}
      </Stack>
      <Typography variant="body2" color="text.secondary">
        Saved in this browser only. Results older than 24 hours are no longer available on the
        server.
      </Typography>

      {visible.length === 0 ? (
        <Stack spacing={2} sx={{ py: 4, alignItems: 'center' }}>
          <Typography color="text.secondary">No checks yet.</Typography>
          <Button component={RouterLink} to="/" variant="contained">
            Check a leaf
          </Button>
        </Stack>
      ) : (
        <List disablePadding>
          {visible.map((entry) => {
            const expired = isExpired(entry, now);
            const when = formatDate(entry.createdAt);
            const content: ReactNode = (
              <>
                <ListItemAvatar sx={{ mr: 1.5 }}>
                  <Avatar
                    variant="rounded"
                    src={entry.thumbnail ?? undefined}
                    alt=""
                    sx={{ width: 56, height: 56, bgcolor: 'action.hover', color: 'text.secondary' }}
                  >
                    <ImageOutlinedIcon />
                  </Avatar>
                </ListItemAvatar>
                <ListItemText
                  primary={describe(entry, labelName)}
                  slotProps={{ secondary: { component: 'div' } }}
                  secondary={
                    <Box
                      sx={{
                        display: 'flex',
                        flexWrap: 'wrap',
                        alignItems: 'center',
                        gap: 1,
                        mt: 0.5,
                      }}
                    >
                      <span>{when}</span>
                      {entry.status === 'completed' && entry.confidence !== null && (
                        <span>Confidence {formatPercent(entry.confidence)}</span>
                      )}
                      {entry.status === 'completed' && entry.isHealthy !== null && (
                        <Chip
                          size="small"
                          color={entry.isHealthy ? 'success' : 'warning'}
                          label={entry.isHealthy ? 'Healthy' : 'Disease'}
                        />
                      )}
                      {expired && <Chip size="small" variant="outlined" label="Expired" />}
                    </Box>
                  }
                />
              </>
            );
            return (
              <ListItem
                key={entry.requestId}
                divider
                disablePadding
                secondaryAction={
                  <IconButton
                    edge="end"
                    aria-label={`Delete check from ${when}`}
                    onClick={() => remove(entry.requestId)}
                  >
                    <DeleteOutlineIcon />
                  </IconButton>
                }
              >
                {expired ? (
                  // The server no longer has the report: nothing to open.
                  <Box sx={{ display: 'flex', alignItems: 'center', py: 1, px: 2, pr: 6 }}>
                    {content}
                  </Box>
                ) : (
                  <ListItemButton component={RouterLink} to={`/result/${entry.requestId}`}>
                    {content}
                  </ListItemButton>
                )}
              </ListItem>
            );
          })}
        </List>
      )}

      <Dialog open={confirmClear} onClose={() => setConfirmClear(false)}>
        <DialogTitle>Clear history?</DialogTitle>
        <DialogContent>
          <DialogContentText>
            All saved checks and thumbnails will be removed from this browser.
          </DialogContentText>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setConfirmClear(false)}>Cancel</Button>
          <Button
            color="error"
            onClick={() => {
              clear();
              setConfirmClear(false);
            }}
          >
            Clear
          </Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
