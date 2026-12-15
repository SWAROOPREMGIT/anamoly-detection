import { Suspense, lazy } from 'react';
import { Link, Route, Routes } from 'react-router-dom';
import Workspace from './components/layout/Workspace';
import { Empty, Skeleton } from './components/ui';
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
  const { demo } = usePreferences();
  return <Workspace>
    <Suspense fallback={<Skeleton label="Loading page" />}>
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
