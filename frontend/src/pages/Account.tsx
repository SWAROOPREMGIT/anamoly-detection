import { useCallback, useState, type FormEvent } from 'react';
import { Bell, LogOut, Trash2 } from 'lucide-react';
import { Link } from 'react-router-dom';
import { accountApi } from '../api/account';
import { Button, Details, Message, PageHeader, Panel, Skeleton, Status, Tabs, TextLink } from '../components/ui';
import { useAction, useQuery } from '../hooks/useQuery';
import { useAccount } from '../providers/Account';
import { usePreferences } from '../providers/Preferences';
import { formatTime } from '../utils/formatters';

type Mode = 'login' | 'register';

export default function Account() {
  const { user, loading, error, signIn, register, signOut, clearError, unread, markAllRead } = useAccount();
  const { api, health, demo } = usePreferences();
  const [mode, setMode] = useState<Mode>('login');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [busy, setBusy] = useState(false);
  const [cameraId, setCameraId] = useState('');
  const [cameraName, setCameraName] = useState('');
  const action = useAction();

  const sources = useQuery(api.sources);
  const loadCameras = useCallback(
    (signal: AbortSignal) => user ? accountApi.cameras(signal) : Promise.resolve([]),
    [user],
  );
  const cameras = useQuery(loadCameras);

  const knownCameras = [
    { value: 'camera_0', label: 'Backend camera 0' },
    { value: 'camera_1', label: 'Backend camera 1' },
    ...(sources.data ?? []).filter(item => item.url)
      .map(item => ({ value: 'camera_' + item.url, label: item.name + ' (' + item.url + ')' })),
  ].filter((item, index, all) => all.findIndex(other => other.value === item.value) === index);

  function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    const task = mode === 'login'
      ? signIn(username.trim(), password)
      : register(username.trim(), password, displayName.trim());
    void task.then(ok => {
      if (ok) { setPassword(''); setDisplayName(''); }
    }).finally(() => setBusy(false));
  }

  function addCamera() {
    if (!cameraId.trim()) return;
    void action.run(async signal => {
      await accountApi.addCamera(cameraId.trim(), cameraName.trim(), signal);
      if (!signal.aborted) { setCameraId(''); setCameraName(''); cameras.reload(); }
    });
  }

  if (loading) return <div className="stack">
    <PageHeader title="My Account" description="Optional sign-in for personal notifications." />
    <Panel title="Account"><Skeleton label="Loading account" /></Panel>
  </div>;

  return <div className="stack">
    <PageHeader title="My Account"
      description="Optional sign-in for personal notifications. AnomalyGuard works fully without an account." />

    {!user ? <Panel title={mode === 'login' ? 'Sign in' : 'Create an account'}
      description="Only used to deliver alerts for the cameras you choose.">
      <div className="panel-content compact-stack">
        <Tabs id="account-mode" label="Account action" selected={mode}
          options={[{ value: 'login', label: 'Sign in' }, { value: 'register', label: 'Register' }]}
          select={value => { setMode(value); clearError(); }} />
        <form onSubmit={submit} className="compact-stack">
          <label className="field"><span>Username</span>
            <input className="input" value={username} autoComplete="username" required
              onChange={event => setUsername(event.target.value)} /></label>
          {mode === 'register' && <label className="field"><span>Display name (optional)</span>
            <input className="input" value={displayName} autoComplete="nickname"
              onChange={event => setDisplayName(event.target.value)} /></label>}
          <label className="field"><span>Password</span>
            <input className="input" type="password" value={password} required
              autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
              onChange={event => setPassword(event.target.value)} /></label>
          {error && <Message tone="danger">{error}</Message>}
          <div className="inline">
            <Button variant="primary" type="submit" disabled={busy}>
              {busy ? 'Please wait…' : mode === 'login' ? 'Sign in' : 'Create account'}
            </Button>
            <span className="small muted">No account is needed for monitoring, uploads or analytics.</span>
          </div>
        </form>
      </div>
    </Panel> : <>
      <Panel title="Signed in" action={<Status tone="success">Optional account</Status>}>
        <div className="panel-content compact-stack">
          <Details items={[
            { label: 'Username', value: user.username, mono: true },
            { label: 'Display name', value: user.displayName ?? '—' },
            { label: 'Member since', value: formatTime(user.createdAt), mono: true },
          ]} />
          <div className="inline">
            <Button onClick={() => void signOut()}><LogOut size={16} aria-hidden />Sign out</Button>
            <Link to="/notifications"><TextLink>Open notifications</TextLink></Link>
          </div>
        </div>
      </Panel>

      <Panel title="Associated cameras"
        description="Personal notifications are created only for alerts from these cameras.">
        <div className="panel-content compact-stack">
          {cameras.error ? <Message tone="danger">{cameras.error}</Message>
            : cameras.loading && !cameras.data ? <Skeleton label="Loading associated cameras" rows={2} />
            : cameras.data?.length ? <div className="table-scroll" role="region" tabIndex={0} aria-label="Associated cameras">
              <table><thead><tr><th scope="col">Camera</th><th scope="col">Identifier</th><th scope="col">Added</th>
                <th scope="col"><span className="visually-hidden">Actions</span></th></tr></thead>
                <tbody>{cameras.data.map(camera => <tr key={camera.cameraId}>
                  <td>{camera.cameraName}</td><td className="mono">{camera.cameraId}</td>
                  <td className="mono">{formatTime(camera.createdAt)}</td>
                  <td className="table-end"><Button variant="quiet" className="icon-button"
                    aria-label={'Remove ' + camera.cameraName} disabled={action.busy}
                    onClick={() => void action.run(async signal => {
                      await accountApi.removeCamera(camera.cameraId, signal);
                      if (!signal.aborted) cameras.reload();
                    })}><Trash2 size={16} aria-hidden /></Button></td>
                </tr>)}</tbody></table>
            </div> : <p className="small muted">No cameras associated yet.</p>}
          <div className="two-columns">
            <label className="field"><span>Camera identifier</span>
              <input className="input" list="known-cameras" value={cameraId}
                placeholder="e.g. camera_0" onChange={event => setCameraId(event.target.value)} />
              <datalist id="known-cameras">{knownCameras.map(item =>
                <option key={item.value} value={item.value}>{item.label}</option>)}</datalist>
            </label>
            <label className="field"><span>Camera name (optional)</span>
              <input className="input" value={cameraName} placeholder="Lobby camera"
                onChange={event => setCameraName(event.target.value)} /></label>
          </div>
          {action.error && <Message tone="danger">{action.error}</Message>}
          <div className="inline">
            <Button variant="primary" onClick={addCamera} disabled={action.busy || !cameraId.trim()}>
              Associate camera
            </Button>
            {!demo && !health.data && <span className="small muted">Backend connection required.</span>}
          </div>
          <p className="small muted">Live sessions report identifiers such as camera_0 or camera_&lt;source&gt;. Saved sources are listed in the suggestions.</p>
        </div>
      </Panel>

      <Panel title="Personal notifications" action={<Link to="/notifications"><TextLink>History</TextLink></Link>}>
        <div className="panel-content compact-stack">
          <div className="inline-between">
            <span className="inline"><Bell size={17} aria-hidden />Unread</span>
            <Status tone={unread > 0 ? 'warning' : 'success'}>{unread}</Status>
          </div>
          <p className="small muted">New alerts for your cameras are delivered here in real time while you are signed in.</p>
          {unread > 0 && <Button onClick={() => void markAllRead()}>Mark all as read</Button>}
        </div>
      </Panel>
    </>}

    {user && <Panel title="Account scope">
      <div className="panel-content"><Details items={[
        { label: 'Login required', value: <Status tone="success">No</Status> },
        { label: 'Anonymous access', value: 'Full application' },
        { label: 'Notifications', value: 'Associated cameras only' },
      ]} /></div>
    </Panel>}

    {!user && <Panel title="What an account adds">
      <div className="panel-content"><Details items={[
        { label: 'Login required', value: <Status tone="success">No</Status> },
        { label: 'Existing features', value: 'Available without signing in' },
        { label: 'Personal alerts', value: 'Fight, Fall, Intrusion for your cameras' },
        { label: 'Privacy', value: 'Each account sees only its own notifications' },
      ]} /></div>
    </Panel>}
  </div>;
}
