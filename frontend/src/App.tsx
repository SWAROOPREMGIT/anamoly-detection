import { Suspense, lazy, useEffect, useState } from 'react';
import { Link, Route, Routes } from 'react-router-dom';
import Workspace from './components/layout/Workspace';
import { LoadingScreen } from './components/LoadingScreen';
import { Empty } from './components/ui';
import { usePreferences } from './providers/Preferences';
import Dashboard from './pages/Dashboard';

const Detection = lazy(() => import('./pages/Detection'));
const Monitoring = lazy(() => import('./pages/LiveMonitoring'));
const Events = lazy(() => import('./pages/Alerts'));
const Analytics = lazy(() => import('./pages/Analytics'));
const Cameras = lazy(() => import('./pages/Cameras'));
const Models = lazy(() => import('./pages/Models'));
const Settings = lazy(() => import('./pages/Settings'));
const Account = lazy(() => import('./pages/Account'));
const Notifications = lazy(() => import('./pages/Notifications'));

export default function App() {
  const { demo, health } = usePreferences();
  const [minimumElapsed, setMinimumElapsed] = useState(false);
  const [maximumElapsed, setMaximumElapsed] = useState(false);

  useEffect(() => {
    const minimum = window.setTimeout(() => setMinimumElapsed(true), 2000);
    const maximum = window.setTimeout(() => setMaximumElapsed(true), 3500);
    return () => { window.clearTimeout(minimum); window.clearTimeout(maximum); };
  }, []);

  // Show the 3D splash on first load, but never hold the app longer than 3.5s.
  if (!maximumElapsed && (!minimumElapsed || health.loading)) {
    return <LoadingScreen full label="Starting AnomalyGuard" />;
  }

  return <Workspace>
    <Suspense fallback={<LoadingScreen />}>
      <Routes key={demo ? 'demo' : 'backend'}>
        <Route path="/" element={<Dashboard />} />
        <Route path="/detection" element={<Detection />} />
        <Route path="/monitoring" element={<Monitoring />} />
        <Route path="/alerts" element={<Events />} />
        <Route path="/analytics" element={<Analytics />} />
        <Route path="/cameras" element={<Cameras />} />
        <Route path="/models" element={<Models />} />
        <Route path="/settings" element={<Settings />} />
        <Route path="/account" element={<Account />} />
        <Route path="/notifications" element={<Notifications />} />
        <Route path="*" element={<Empty title="Page unavailable"
          action={<Link to="/" className="button button-primary">Back to overview</Link>} />} />
      </Routes>
    </Suspense>
  </Workspace>;
}
