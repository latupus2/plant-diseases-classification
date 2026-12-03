import type { RouteObject } from 'react-router';
import { AppLayout } from './components/AppLayout';
import { NotFoundPage } from './components/NotFoundPage';
import { CropsPage } from './features/classes/CropsPage';
import { HistoryPage } from './features/history/HistoryPage';
import { ResultPage } from './features/prediction/ResultPage';
import { UploadPage } from './features/upload/UploadPage';

export const routes: RouteObject[] = [
  {
    element: <AppLayout />,
    children: [
      { index: true, element: <UploadPage /> },
      { path: 'result/:requestId', element: <ResultPage /> },
      { path: 'crops', element: <CropsPage /> },
      { path: 'history', element: <HistoryPage /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
];
