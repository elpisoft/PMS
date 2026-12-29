import React from 'react';
import ReactDOM from 'react-dom/client';
import { QueryClientProvider } from '@tanstack/react-query';
import '@fontsource/inter/600.css';
import '@fontsource/inter/700.css';
import '@fontsource/inter/800.css';
import '@fontsource/inter/900.css';
import '@fontsource/plus-jakarta-sans/400.css';
import '@fontsource/plus-jakarta-sans/500.css';
import App from './app/App';
import './index.css';
import { queryClient } from './lib/queryClient';
import { SessionEndedModal } from './components/modals/SessionEndedModal';

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <App />
      {/* Outside the router so it also covers the pages that take over the whole screen (client concern 7). */}
      <SessionEndedModal />
    </QueryClientProvider>
  </React.StrictMode>
);