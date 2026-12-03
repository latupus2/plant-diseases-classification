import CancelOutlined from '@mui/icons-material/CancelOutlined';
import CheckCircleOutlined from '@mui/icons-material/CheckCircleOutlined';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import Grid from '@mui/material/Grid';
import List from '@mui/material/List';
import ListItem from '@mui/material/ListItem';
import ListItemIcon from '@mui/material/ListItemIcon';
import ListItemText from '@mui/material/ListItemText';
import Typography from '@mui/material/Typography';

const DO = [
  'One leaf, close up, filling most of the frame',
  'Even daylight, no flash or filters',
  'Leaf in sharp focus',
  'Plain background if possible',
];

const AVOID = [
  'The whole plant or several leaves',
  'Blurry or dark photos',
  'Strong shadows or glare',
];

/** Static guidance shown before upload. Deliberately not interactive (spec §7). */
export function PhotoTips() {
  return (
    <Card variant="outlined" component="section" aria-labelledby="photo-tips-title">
      <CardContent>
        <Typography id="photo-tips-title" variant="subtitle1" component="h2" gutterBottom>
          How to take a good photo
        </Typography>
        <Typography variant="body2" color="text.secondary">
          The model learned from close-ups of single leaves, so photos like that work best.
        </Typography>
        <Grid container columnSpacing={2}>
          <Grid size={{ xs: 12, sm: 6 }}>
            <List dense aria-label="Do">
              {DO.map((tip) => (
                <ListItem key={tip} disableGutters>
                  <ListItemIcon sx={{ minWidth: 32 }}>
                    <CheckCircleOutlined color="success" fontSize="small" />
                  </ListItemIcon>
                  <ListItemText primary={tip} />
                </ListItem>
              ))}
            </List>
          </Grid>
          <Grid size={{ xs: 12, sm: 6 }}>
            <List dense aria-label="Avoid">
              {AVOID.map((tip) => (
                <ListItem key={tip} disableGutters>
                  <ListItemIcon sx={{ minWidth: 32 }}>
                    <CancelOutlined color="error" fontSize="small" />
                  </ListItemIcon>
                  <ListItemText primary={tip} />
                </ListItem>
              ))}
            </List>
          </Grid>
        </Grid>
      </CardContent>
    </Card>
  );
}
