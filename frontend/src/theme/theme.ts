import { createTheme } from '@mui/material/styles';

// Light and dark schemes; the active one is chosen with useColorScheme()
// and persisted by MUI in localStorage.
export const theme = createTheme({
  cssVariables: { colorSchemeSelector: 'class' },
  colorSchemes: {
    light: {
      palette: {
        primary: { main: '#2e7d32' },
        secondary: { main: '#6d4c41' },
      },
    },
    dark: {
      palette: {
        primary: { main: '#81c784' },
        secondary: { main: '#bcaaa4' },
      },
    },
  },
  shape: { borderRadius: 10 },
});
