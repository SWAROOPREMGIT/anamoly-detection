import { Moon, Sun } from 'lucide-react';
import { apiOrigin } from '../api/client';
import { usePreferences } from '../providers/Preferences';
import { Button, Details, PageHeader, Panel, Status } from '../components/ui';
import { formatTime, unavailable } from '../utils/formatters';
import manifest from '../../package.json';

function displayEndpoint() {
  if (!apiOrigin) return 'Same-origin /api';
  try { return new URL(apiOrigin, window.location.origin).origin; }
  catch { return 'Configured API origin'; }
}

export default function Settings() {
  const { theme, setTheme, motion, setMotion, demo, setDemo, health, healthLabel, status } = usePreferences();
  return <div className="stack settings-page">
    <PageHeader title="Settings" description="Set your workspace preferences and check the backend connection." />
    <Panel title="Appearance" description="Choose the interface theme and motion preference.">
      <div className="panel-content compact-stack">
        <fieldset className="theme-options">
          <legend className="visually-hidden">Color theme</legend>
          <label className="theme-option">
            <input type="radio" name="theme" checked={theme === 'obsidian'} onChange={() => setTheme('obsidian')} />
            <span className="theme-preview preview-obsidian" aria-hidden><i /><span><b /><b /></span></span>
            <span className="theme-label"><Moon size={16} aria-hidden />Obsidian</span>
          </label>
          <label className="theme-option">
            <input type="radio" name="theme" checked={theme === 'porcelain'} onChange={() => setTheme('porcelain')} />
            <span className="theme-preview preview-porcelain" aria-hidden><i /><span><b /><b /></span></span>
            <span className="theme-label"><Sun size={17} aria-hidden />Porcelain</span>
          </label>
        </fieldset>
        <div className="setting-row">
          <div><strong>Reduce motion</strong><p className="small">Shorten interface transitions. System motion preferences are respected.</p></div>
          <label className="switch"><input type="checkbox" aria-label="Reduce motion" checked={motion === 'reduce'}
            onChange={event => setMotion(event.target.checked ? 'reduce' : 'system')} /><span aria-hidden /></label>
        </div>
      </div>
    </Panel>
    <Panel title="Backend connection" action={<Button onClick={() => { health.reload(); status.reload(); }}>Check connection</Button>}>
      <div className="panel-content"><Details items={[
        { label: 'Backend status', value: <Status tone={health.data ? 'success' : 'neutral'}>{healthLabel}</Status> },
        { label: 'API origin', value: displayEndpoint(), mono: true },
        { label: 'Backend version', value: health.data?.version ?? unavailable, mono: true },
        { label: 'Last health response', value: formatTime(health.data?.timestamp), mono: true },
      ]} /></div>
    </Panel>
    <Panel title="Research prototype">
      <div className="panel-content compact-stack">
        <div className="setting-row">
          <div><strong>Demo mode</strong><p className="small">Use synthetic examples for this browser session. Backend connection status stays live.</p></div>
          <label className="switch"><input type="checkbox" aria-label="Demo mode" checked={demo}
            onChange={event => setDemo(event.target.checked)} /><span aria-hidden /></label>
        </div>
        <Details items={[{ label: 'Frontend version', value: manifest.version, mono: true },
          { label: 'Workspace', value: 'AnomalyGuard AI research prototype' }]} />
      </div>
    </Panel>
  </div>;
}
