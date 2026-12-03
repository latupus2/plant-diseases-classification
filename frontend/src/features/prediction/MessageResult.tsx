import Alert from '@mui/material/Alert';
import AlertTitle from '@mui/material/AlertTitle';
import type { ReactNode } from 'react';

interface MessageResultProps {
  severity: 'error' | 'warning' | 'info';
  title: string;
  children: ReactNode;
  action?: ReactNode;
}

/** Non-result outcomes: failed, timeout, expired, unknown status. */
export function MessageResult({ severity, title, children, action }: MessageResultProps) {
  return (
    <Alert severity={severity} action={action} role="alert">
      <AlertTitle component="h1">{title}</AlertTitle>
      {children}
    </Alert>
  );
}
