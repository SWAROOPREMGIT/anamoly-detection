import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Bell, LogOut, Trash2 } from 'lucide-react';
import { Link } from 'react-router-dom';
import { accountApi } from '../api/account';
import { Button, Details, Message, PageHeader, Panel, Skeleton, Status, Tabs, TextLink } from '../components/ui';
import { useAction, useQuery } from '../hooks/useQuery';
import { useAccount } from '../providers/Account';
import { usePreferences } from '../providers/Preferences';
import { formatTime } from '../utils/formatters';

type Mode = 'login' | 'register';
const emptyContact = {
  fullName: '', email: '', countryCode: '+91', mobileNumber: '', whatsappNumber: '', sameWhatsapp: true,
};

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
  const [contact, setContact] = useState(emptyContact);
  const [preferences, setPreferences] = useState({ sms: false, whatsapp: false, email: false });
  const [phoneCode, setPhoneCode] = useState('');
  const [whatsappCode, setWhatsappCode] = useState('');
  const [contactStatus, setContactStatus] = useState<string | null>(null);
  const [verifyStatus, setVerifyStatus] = useState<string | null>(null);
  const [channelStatus, setChannelStatus] = useState<string | null>(null);
  const action = useAction();

  const sources = useQuery(api.sources);
  const loadCameras = useCallback(
    (signal: AbortSignal) => user ? accountApi.cameras(signal) : Promise.resolve([]),
    [user],
  );
  const cameras = useQuery(loadCameras);
  const loadProfile = useCallback(
    (signal: AbortSignal) => user ? accountApi.profile(signal) : Promise.resolve(null),
    [user],
  );
  const profile = useQuery(loadProfile);

  useEffect(() => {
    if (!profile.data) return;
    setContact({
      fullName: profile.data.contact.fullName ?? '',
      email: profile.data.contact.email ?? '',
      countryCode: profile.data.contact.countryCode,
      mobileNumber: profile.data.contact.mobileNumber ?? '',
      whatsappNumber: profile.data.contact.whatsappNumber ?? '',
      sameWhatsapp: profile.data.contact.sameWhatsapp,
    });
    setPreferences(profile.data.preferences);
  }, [profile.data]);

  const knownCameras = [
    { value: 'camera_0', label: 'Backend camera 0' },
    { value: 'camera_1', label: 'Backend camera 1' },
    ...(sources.data ?? []).filter(item => item.url)
      .map(item => ({ value: item.id, label: item.name + ' (' + item.url + ')' })),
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

  function saveContact(event: FormEvent) {
    event.preventDefault();
    setContactStatus(null);
    void action.run(async signal => {
      await accountApi.updateProfile(contact, signal);
      if (!signal.aborted) { setContactStatus('Contact details saved. Changed numbers or email must be verified again.'); profile.reload(false); }
    });
  }

  function requestVerification(channel: 'email' | 'phone' | 'whatsapp') {
    setVerifyStatus(null);
    void action.run(async signal => {
      const result = await accountApi.sendOtp(channel, signal);
      if (!signal.aborted) setVerifyStatus(`${channel} verification: ${result.status}${result.detail ? ' - ' + result.detail : ''}`);
    });
  }

  function verify(channel: 'phone' | 'whatsapp', code: string) {
    setVerifyStatus(null);
    void action.run(async signal => {
      if (channel === 'phone') await accountApi.verifyPhone(code, signal);
      else await accountApi.verifyWhatsapp(code, signal);
      if (!signal.aborted) {
        setVerifyStatus(`${channel} number verified.`);
        setPhoneCode(''); setWhatsappCode(''); profile.reload(false);
      }
    });
  }

  function savePreferences() {
    setChannelStatus(null);
    void action.run(async signal => {
      await accountApi.updatePreferences(preferences, signal);
      if (!signal.aborted) { setChannelStatus('Notification preferences saved.'); profile.reload(false); }
    });
  }

  function sendTest(channel: 'sms' | 'whatsapp' | 'email') {
    setChannelStatus(null);
    void action.run(async signal => {
      await accountApi.testNotification(channel, signal);
      if (!signal.aborted) setChannelStatus(`Test ${channel} processed. See the delivery history.`);
    });
  }

  if (loading) return <div className="stack">
    <PageHeader title="My Account" description="Optional sign-in for personal notifications." />
    <Panel title="Account"><Skeleton label="Loading account" /></Panel>
  </div>;

  return <div className="stack">
    <PageHeader title="My Account"
      description="Optional sign-in for personal notifications. VeoNex works fully without an account." />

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
            { label: 'Display name', value: user.displayName ?? profile.data?.contact.fullName ?? '—' },
            { label: 'Member since', value: formatTime(user.createdAt), mono: true },
          ]} />
          <div className="inline">
            <Button onClick={() => void signOut()}><LogOut size={16} aria-hidden />Sign out</Button>
            <Link to="/notifications"><TextLink>Open notifications</TextLink></Link>
          </div>
        </div>
      </Panel>

      <Panel title="Contact details" description="Used only for emergency alerts you enable.">
        {profile.loading && !profile.data ? <Skeleton label="Loading contact details" rows={2} />
          : <form className="panel-content compact-stack" onSubmit={saveContact}>
            <div className="two-columns">
              <label className="field"><span>Full name</span>
                <input className="input" value={contact.fullName}
                  onChange={event => setContact({ ...contact, fullName: event.target.value })} /></label>
              <label className="field"><span>Email address</span>
                <input className="input" type="email" value={contact.email}
                  onChange={event => setContact({ ...contact, email: event.target.value })} /></label>
            </div>
            <div className="two-columns">
              <label className="field"><span>Country code</span>
                <input className="input" value={contact.countryCode} placeholder="+91"
                  onChange={event => setContact({ ...contact, countryCode: event.target.value })} /></label>
              <label className="field"><span>Mobile number</span>
                <input className="input" value={contact.mobileNumber} placeholder="9876543210"
                  onChange={event => setContact({ ...contact, mobileNumber: event.target.value,
                    whatsappNumber: contact.sameWhatsapp ? event.target.value : contact.whatsappNumber })} /></label>
            </div>
            <label className="checkbox"><input type="checkbox" checked={contact.sameWhatsapp}
              onChange={event => setContact({ ...contact, sameWhatsapp: event.target.checked,
                whatsappNumber: event.target.checked ? contact.mobileNumber : contact.whatsappNumber })} />
              Use the same number for WhatsApp</label>
            {!contact.sameWhatsapp && <label className="field"><span>WhatsApp number</span>
              <input className="input" value={contact.whatsappNumber}
                onChange={event => setContact({ ...contact, whatsappNumber: event.target.value })} /></label>}
            {action.error && <Message tone="danger">{action.error}</Message>}
            {contactStatus && <Message tone="success">{contactStatus}</Message>}
            <div className="inline"><Button variant="primary" type="submit" disabled={action.busy}>
              {action.busy ? 'Saving…' : 'Save contact details'}</Button>
              <span className="small muted">Numbers use E.164, e.g. +919876543210.</span></div>
          </form>}
      </Panel>

      <Panel title="Verification" description="Alerts are sent only to verified contacts.">
        <div className="panel-content compact-stack">
          {profile.data && <Details items={[
            { label: 'Email', value: <Status tone={profile.data.verification.email ? 'success' : 'warning'}>
              {profile.data.verification.email ? 'Verified' : 'Not verified'}</Status> },
            { label: 'Mobile (SMS)', value: <Status tone={profile.data.verification.phone ? 'success' : 'warning'}>
              {profile.data.verification.phone ? 'Verified' : 'Not verified'}</Status> },
            { label: 'WhatsApp', value: <Status tone={profile.data.verification.whatsapp ? 'success' : 'warning'}>
              {profile.data.verification.whatsapp ? 'Verified' : 'Not verified'}</Status> },
          ]} />}
          <div className="inline">
            <Button onClick={() => requestVerification('email')} disabled={action.busy || !contact.email}>
              Send email verification</Button>
            <Button onClick={() => requestVerification('phone')} disabled={action.busy || !contact.mobileNumber}>
              Send SMS code</Button>
            <Button onClick={() => requestVerification('whatsapp')} disabled={action.busy || !contact.whatsappNumber}>
              Send WhatsApp code</Button>
          </div>
          <div className="two-columns">
            <label className="field"><span>SMS code</span>
              <input className="input" value={phoneCode} inputMode="numeric" maxLength={6}
                onChange={event => setPhoneCode(event.target.value)} /></label>
            <div className="field"><span aria-hidden>&nbsp;</span>
              <Button onClick={() => verify('phone', phoneCode)} disabled={action.busy || phoneCode.length !== 6}>
                Verify mobile</Button></div>
          </div>
          <div className="two-columns">
            <label className="field"><span>WhatsApp code</span>
              <input className="input" value={whatsappCode} inputMode="numeric" maxLength={6}
                onChange={event => setWhatsappCode(event.target.value)} /></label>
            <div className="field"><span aria-hidden>&nbsp;</span>
              <Button onClick={() => verify('whatsapp', whatsappCode)} disabled={action.busy || whatsappCode.length !== 6}>
                Verify WhatsApp</Button></div>
          </div>
          {verifyStatus && <Message tone="neutral">{verifyStatus}</Message>}
          <p className="small muted">When no provider is configured, messages are written to backend/results/notification_outbox.log for local development.</p>
        </div>
      </Panel>

      <Panel title="Notification channels" description="Emergency alerts are sent only for associated cameras.">
        <div className="panel-content compact-stack">
          <label className="checkbox"><input type="checkbox" checked={preferences.sms}
            onChange={event => setPreferences({ ...preferences, sms: event.target.checked })} />
            SMS {profile.data?.verification.phone ? <Status tone="success">Verified</Status> : <Status tone="warning">Not verified</Status>}</label>
          <label className="checkbox"><input type="checkbox" checked={preferences.whatsapp}
            onChange={event => setPreferences({ ...preferences, whatsapp: event.target.checked })} />
            WhatsApp {profile.data?.verification.whatsapp ? <Status tone="success">Verified</Status> : <Status tone="warning">Not verified</Status>}</label>
          <label className="checkbox"><input type="checkbox" checked={preferences.email}
            onChange={event => setPreferences({ ...preferences, email: event.target.checked })} />
            Email {profile.data?.verification.email ? <Status tone="success">Verified</Status> : <Status tone="warning">Not verified</Status>}</label>
          <div className="inline">
            <Button variant="primary" onClick={savePreferences} disabled={action.busy}>Save preferences</Button>
            <Button onClick={() => sendTest('sms')} disabled={action.busy || !profile.data?.verification.phone}>Test SMS</Button>
            <Button onClick={() => sendTest('whatsapp')} disabled={action.busy || !profile.data?.verification.whatsapp}>Test WhatsApp</Button>
            <Button onClick={() => sendTest('email')} disabled={action.busy || !profile.data?.verification.email}>Test email</Button>
          </div>
          {channelStatus && <Message tone="neutral">{channelStatus}</Message>}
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

    {!user && <Panel title="What an account adds">
      <div className="panel-content"><Details items={[
        { label: 'Login required', value: <Status tone="success">No</Status> },
        { label: 'Existing features', value: 'Available without signing in' },
        { label: 'Personal alerts', value: 'Fight, Fall, Intrusion for your cameras' },
        { label: 'Channels', value: 'In-app, SMS, WhatsApp and email' },
        { label: 'Privacy', value: 'Each account sees only its own notifications' },
      ]} /></div>
    </Panel>}
  </div>;
}
