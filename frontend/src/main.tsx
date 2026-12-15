import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import '@fontsource-variable/geist/wght.css';
import '@fontsource-variable/geist-mono/wght.css';
import App from './App';
import { AccountProvider } from './providers/Account';
import { PreferencesProvider } from './providers/Preferences';
import './index.css';

const root = document.getElementById('root');
if (!root) throw new Error('Application root is missing.');
createRoot(root).render(
  <StrictMode>
    <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <PreferencesProvider><AccountProvider><App /></AccountProvider></PreferencesProvider>
    </BrowserRouter>
  </StrictMode>,
);
