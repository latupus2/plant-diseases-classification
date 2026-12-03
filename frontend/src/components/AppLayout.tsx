import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Container from '@mui/material/Container';
import AppBar from '@mui/material/AppBar';
import Toolbar from '@mui/material/Toolbar';
import Typography from '@mui/material/Typography';
import { Link as RouterLink, Outlet } from 'react-router';
import { ModelFooter } from './ModelFooter';
import { ThemeToggle } from './ThemeToggle';

export function AppLayout() {
  return (
    <Box sx={{ minHeight: '100dvh', display: 'flex', flexDirection: 'column' }}>
      <AppBar position="sticky" elevation={0}>
        <Toolbar sx={{ gap: 1 }}>
          <Typography
            variant="h6"
            component={RouterLink}
            to="/"
            noWrap
            sx={{ flexGrow: 1, minWidth: 0, color: 'inherit', textDecoration: 'none' }}
          >
            Plant Leaf Diagnosis
          </Typography>
          <Box component="nav" aria-label="Main">
            <Button component={RouterLink} to="/crops" color="inherit" size="small">
              Crops
            </Button>
            <Button component={RouterLink} to="/history" color="inherit" size="small">
              History
            </Button>
          </Box>
          <ThemeToggle />
        </Toolbar>
      </AppBar>

      <Container component="main" maxWidth="md" sx={{ flexGrow: 1, py: { xs: 2, sm: 4 } }}>
        <Outlet />
      </Container>

      <ModelFooter />
    </Box>
  );
}
