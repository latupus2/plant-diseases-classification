import CheckCircleOutlined from '@mui/icons-material/CheckCircleOutlined';
import WarningAmberOutlined from '@mui/icons-material/WarningAmberOutlined';
import Chip from '@mui/material/Chip';
import LinearProgress from '@mui/material/LinearProgress';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import type { CompletedOutcome } from '../../api/models';
import { useNameLookup } from '../classes/useNameLookup';
import { formatPercent } from './format';
import { TopKList } from './TopKList';

export function CompletedResult({ outcome }: { outcome: CompletedOutcome }) {
  const names = useNameLookup();
  const { prediction } = outcome;
  const cropName = names.cropName(prediction.cropId);
  const conditionName = names.conditionName(prediction.label);
  const confidence = formatPercent(prediction.confidence);

  return (
    <Stack spacing={3}>
      <Stack spacing={1}>
        <Typography variant="overline" color="text.secondary">
          Likely result
        </Typography>
        <Typography variant="h4" component="h1">
          {cropName}
        </Typography>
        {prediction.isHealthy ? (
          <Chip
            icon={<CheckCircleOutlined />}
            label="Likely a healthy leaf"
            color="success"
            sx={{ alignSelf: 'flex-start' }}
          />
        ) : (
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
            <WarningAmberOutlined color="warning" />
            <Typography variant="h6" component="p">
              Likely {conditionName.toLowerCase()}
            </Typography>
          </Stack>
        )}
      </Stack>

      <div>
        <Stack direction="row" sx={{ justifyContent: 'space-between' }}>
          <Typography variant="body2">Model confidence</Typography>
          <Typography variant="body2" sx={{ fontWeight: 600 }}>
            {confidence}
          </Typography>
        </Stack>
        <LinearProgress
          variant="determinate"
          value={Math.round(prediction.confidence * 100)}
          color={prediction.isHealthy ? 'success' : 'primary'}
          aria-label={`Model confidence: ${confidence}`}
          sx={{ mt: 0.5, height: 8, borderRadius: 4 }}
        />
        <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.5 }}>
          Crop {formatPercent(prediction.cropConfidence)} · condition{' '}
          {formatPercent(prediction.conditionConfidence)}
        </Typography>
      </div>

      <TopKList title="Top matches" scores={outcome.topK} />
    </Stack>
  );
}
