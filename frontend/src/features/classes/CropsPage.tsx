import SearchOutlined from '@mui/icons-material/SearchOutlined';
import Alert from '@mui/material/Alert';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import Chip from '@mui/material/Chip';
import CircularProgress from '@mui/material/CircularProgress';
import InputAdornment from '@mui/material/InputAdornment';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useMemo, useState } from 'react';
import type { ClassCatalog, ConditionInfo, CropInfo } from '../../api/models';
import { useClassCatalog } from '../../api/queries';

interface CropGroup {
  crop: CropInfo;
  conditions: ConditionInfo[];
}

function groupByCrop(catalog: ClassCatalog, query: string): CropGroup[] {
  const needle = query.trim().toLowerCase();
  const byName = (a: { name: string }, b: { name: string }) => a.name.localeCompare(b.name);

  return [...catalog.crops].sort(byName).flatMap((crop) => {
    const conditions = catalog.conditions
      .filter((condition) => condition.cropId === crop.id)
      .sort((a, b) => Number(b.isHealthy) - Number(a.isHealthy) || byName(a, b));
    if (!needle || crop.name.toLowerCase().includes(needle)) return [{ crop, conditions }];
    const matching = conditions.filter((c) => c.name.toLowerCase().includes(needle));
    return matching.length > 0 ? [{ crop, conditions: matching }] : [];
  });
}

export function CropsPage() {
  const { data: catalog, isPending, isError } = useClassCatalog();
  const [query, setQuery] = useState('');
  const groups = useMemo(() => (catalog ? groupByCrop(catalog, query) : []), [catalog, query]);

  return (
    <Stack spacing={3}>
      <div>
        <Typography variant="h5" component="h1" gutterBottom>
          Supported crops
        </Typography>
        <Typography color="text.secondary">
          The model recognizes these crops and conditions. Photos of other plants can't be
          diagnosed.
        </Typography>
      </div>

      {isPending && <CircularProgress aria-label="Loading crops" sx={{ alignSelf: 'center' }} />}
      {isError && <Alert severity="error">Couldn't load the list of supported crops.</Alert>}

      {catalog && (
        <>
          <TextField
            label="Search crops or conditions"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            slotProps={{
              input: {
                startAdornment: (
                  <InputAdornment position="start">
                    <SearchOutlined />
                  </InputAdornment>
                ),
              },
            }}
          />
          {groups.length === 0 && (
            <Typography color="text.secondary">Nothing matches “{query.trim()}”.</Typography>
          )}
          <Stack spacing={2} component="ul" sx={{ listStyle: 'none', p: 0, m: 0 }}>
            {groups.map(({ crop, conditions }) => (
              <Card key={crop.id} component="li" variant="outlined">
                <CardContent>
                  <Typography variant="h6" component="h2" gutterBottom>
                    {crop.name}
                  </Typography>
                  <Stack direction="row" useFlexGap sx={{ flexWrap: 'wrap', gap: 1 }}>
                    {conditions.map((condition) => (
                      <Chip
                        key={condition.label}
                        label={condition.name}
                        size="small"
                        color={condition.isHealthy ? 'success' : 'default'}
                        variant={condition.isHealthy ? 'filled' : 'outlined'}
                      />
                    ))}
                  </Stack>
                </CardContent>
              </Card>
            ))}
          </Stack>
        </>
      )}
    </Stack>
  );
}
