import { useEffect, useRef, useState } from 'react';
import { Activity, BellOff, Camera, Play, ShieldAlert, Square, VideoOff } from 'lucide-react';
import { Link, useSearchParams } from 'react-router-dom';
import { apiOrigin } from '../api/client';
import type { FeedEvent } from '../api/contracts';
import { usePreferences } from '../providers/Preferences';
import { errorMessage, useAction, useQuery } from '../hooks/useQuery';
import { Button, Details, Empty, Message, PageHeader, Panel, Skeleton, Status, TextLink } from '../components/ui';
import { classTone, formatNumber, formatScore, formatTime } from '../utils/formatters';

function Preview() {
  const [enabled, setEnabled] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const video = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    if (!enabled) return;
    let disposed = false;
    let stream: MediaStream | null = null;
    const capture = navigator.mediaDevices?.getUserMedia({ video: true, audio: false });
    if (!capture) setError('Local camera preview is unavailable in this browser context.');
    else void capture.then(value => {
      if (disposed) { value.getTracks().forEach(track => track.stop()); return; }
      stream = value;
      if (video.current) video.current.srcObject = stream;
    }, cause => { if (!disposed) setError(errorMessage(cause)); });
    return () => { disposed = true; stream?.getTracks().forEach(track => track.stop()); };
  }, [enabled]);

  return <div className="compact-stack">
    {enabled && !error && <video className="live-preview" ref={video} aria-label="Local camera preview" muted autoPlay playsInline />}
    {error && <Message tone="neutral">{error}</Message>}
    <Button onClick={() => { setError(null); setEnabled(value => !value); }}><Camera size={16} aria-hidden />
      {enabled ? 'Close local preview' : 'Open local preview'}</Button>
    <p className="small">The browser preview uses this device’s camera. The backend reports inference events separately.</p>
  </div>;
}

export default function LiveMonitoring() {
  const { api, demo, status, health } = usePreferences();
  const monitor = useQuery(api.monitoring, 12_000);
  const sources = useQuery(api.sources);
  const action = useAction();
  const [searchParams] = useSearchParams();
  // Allows "Monitor" on the Sources page to preselect that camera.
  const [source, setSource] = useState(searchParams.get('source') ?? '');
  const [confirmed, setConfirmed] = useState(false);
  const [events, setEvents] = useState<FeedEvent[]>([]);
  const [connectionAttempt, retryConnection] = useState(0);
  const [connection, setConnection] = useState<'waiting' | 'connected' | 'unavailable' | 'ended'>('waiting');
  const [streamUnavailable, setStreamUnavailable] = useState(false);
  const active = monitor.data?.active === true;
  const serving = status.data?.modelLoaded === true;
  const dummyMode = status.data?.dummyMode === true || monitor.data?.isDummy === true;
  const liveReady = serving || status.data?.liveReady === true;
  const live = active && liveReady && !demo && !!health.data;
  const selected = source === 'local-0' ? '0' : source === 'local-1' ? '1'
    : sources.data?.find(item => item.id === source)?.url;

  useEffect(() => {
    setEvents([]);
    setConnection('waiting');
    setStreamUnavailable(false);
    if (!live) return;
    return api.subscribe({
      open: () => setConnection('connected'),
      event: item => {
        if (item.modelLoaded === true || item.isDummy === true) {
          setEvents(previous => [item, ...previous].slice(0, 20));
        }
      },
      ended: () => { setConnection('ended'); monitor.reload(false); },
      unavailable: () => { setConnection('unavailable'); monitor.reload(false); },
    });
  }, [api, live, monitor.data?.startedAt, monitor.reload, connectionAttempt]);

  const latest = live ? events[0] ?? ((monitor.data?.latest?.modelLoaded || monitor.data?.latest?.isDummy) ? monitor.data.latest : null) : null;
  const cameraStatus = latest?.cameraStatus ?? monitor.data?.cameraStatus ?? (active ? 'connected' : 'disconnected');
  const detectionStatus = latest?.detectionStatus ?? monitor.data?.detectionStatus ?? (active ? 'monitoring' : 'idle');
  const alertStatus = latest?.alertStatus ?? monitor.data?.alertStatus ?? 'idle';
  const confirmedAnomaly = latest?.confirmedAnomaly ?? monitor.data?.confirmedAnomaly ?? false;
  const alarmActive = latest?.alarmActive ?? monitor.data?.alarmActive === true;
  const openSession = (start: boolean) => void action.run(async signal => {
    if (start && selected) await api.start(selected, signal);
    else if (!start) await api.stop(signal);
    if (!signal.aborted) { monitor.reload(); status.reload(); }
  });
  const silenceAlarm = () => void action.run(async signal => {
    await api.stopAlarm?.(signal);
    if (!signal.aborted) monitor.reload(false);
  });

  return <div className="stack">
    <PageHeader title="Monitoring" description="Real-time camera capture, sliding-window inference, and confirmed anomaly alerting."
      action={<Link to="/cameras" className="button button-secondary"><Camera size={17} aria-hidden />Manage sources</Link>} />
    {demo ? <Message>Demo mode is using example data. Start and stop controls are available with a live backend.</Message>
      : monitor.error && <Message tone="neutral" action={<Button onClick={() => monitor.reload()}>Retry</Button>}>{monitor.error}</Message>}
    {live && confirmedAnomaly && <Message tone="danger" action={alarmActive ? <Button variant="danger" onClick={silenceAlarm} disabled={action.busy}>
      <BellOff size={16} aria-hidden />Silence alarm</Button> : undefined}>
      <strong><ShieldAlert size={16} aria-hidden /> Confirmed Anomaly Alert:</strong> {latest?.label ?? 'Anomaly'} detected at {formatScore(latest?.score)} confidence.
    </Message>}
    <div className="overview-panels monitor-panels">
      <Panel title="Demo session" action={<Status tone={active && health.data ? 'success' : 'neutral'}>
        {demo ? 'Demo mode' : !health.data || monitor.error ? 'Unavailable' : active ? 'Active' : monitor.loading ? 'Checking' : 'Idle'}</Status>}>
        <div className="panel-content compact-stack">
          <Details items={[
            { label: 'Backend API', value: health.data ? 'Connected' : 'Unavailable' },
            { label: 'Model checkpoint', value: demo ? 'Example' : active ? (monitor.data?.isDummy ? 'Dummy test mode' : monitor.data?.modelMode ?? 'Unknown') : serving ? 'Loaded' : dummyMode ? 'Dummy test mode' : status.data?.modelLoaded === false ? 'Unloaded' : 'Unknown' },
            { label: 'Inference model', value: active ? monitor.data?.modelMode ?? 'Unknown' : '—', mono: true },
            { label: 'Camera connection', value: active ? cameraStatus : 'disconnected', mono: true },
            { label: 'Detection status', value: active ? detectionStatus : 'idle', mono: true },
            { label: 'Alert status', value: active ? alertStatus : 'idle', mono: true },
            { label: 'Frames received', value: active && health.data ? formatNumber(monitor.data?.frames) : '—', mono: true },
            { label: 'Session started', value: formatTime(active && health.data ? monitor.data?.startedAt : null), mono: true },
          ]} />
          {action.error && <Message tone="danger">{action.error}</Message>}
          {active && health.data && !demo ? <div className="inline">
            <Button onClick={() => openSession(false)} disabled={action.busy}><Square size={16} aria-hidden />Stop session</Button>
          </div> : !demo && <div className="compact-stack">
            <label className="field"><span>Approved demo source</span>
              <select value={source} onChange={event => { setSource(event.target.value); setConfirmed(false); }}
                disabled={!health.data || !monitor.data || action.busy}>
                <option value="">Select source</option>
                <option value="local-0">Backend camera 0</option><option value="local-1">Backend camera 1</option>
                {sources.data?.filter(item => item.url).map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
              </select>
            </label>
            {selected && <label className="checkbox"><input type="checkbox" checked={confirmed}
              onChange={event => setConfirmed(event.target.checked)} />This source is approved for the demo.</label>}
            <div className="inline">
              <Button variant="primary" onClick={() => openSession(true)} disabled={!selected || !confirmed || !liveReady
                || !health.data || !monitor.data || action.busy || monitor.loading}><Play size={16} aria-hidden />Start demo session</Button>
            </div>
          </div>}
        </div>
      </Panel>
      <Panel title="Latest prediction" description="Reported by the serving model.">
        <div className="panel-content">
          {latest ? <div className="compact-stack">
            <div className="inline-between"><Status tone={confirmedAnomaly ? 'danger' : classTone(latest.label)}>{latest.label}</Status>
              <strong className="mono">{formatScore(latest.score)}</strong></div>
            <Details items={[
              { label: 'Inference model', value: latest.modelMode ?? '—', mono: true },
              { label: 'Frame', value: formatNumber(latest.frame), mono: true },
              { label: 'Detection status', value: detectionStatus, mono: true },
              { label: 'Alert status', value: alertStatus, mono: true },
              { label: 'Consecutive clips', value: latest.consecutiveCount != null && latest.consecutiveRequired != null
                ? `${latest.consecutiveCount}/${latest.consecutiveRequired}` : '—', mono: true },
              { label: 'Reported at', value: formatTime(latest.timestamp), mono: true },
            ]} />
          </div> : <Empty icon={<VideoOff size={22} />} title={!health.data ? 'Feed unavailable' : 'No model prediction'}
            description="An active monitoring session is required to stream live predictions." />}
        </div>
      </Panel>
    </div>
    {live && <Panel title="Live camera feed" action={<Status tone={cameraStatus === 'connected' ? 'success' : cameraStatus === 'reconnecting' ? 'warning' : 'neutral'}>{cameraStatus}</Status>}>
      <div className="panel-content compact-stack">
        {!streamUnavailable ? <img key={monitor.data?.startedAt ?? 'live'} className="live-preview"
          src={apiOrigin + '/api/live/video_feed' + (monitor.data?.startedAt ? '?session=' + encodeURIComponent(monitor.data.startedAt) : '')}
          alt="Live camera feed with detection overlay" onError={() => setStreamUnavailable(true)} />
          : <Message tone="neutral">Live video stream is awaiting frames from the backend camera.</Message>}
      </div>
    </Panel>}
    {live && /^\d+$/.test(monitor.data?.source ?? '') && <Panel title="Local preview">
      <div className="panel-content"><Preview /></div>
    </Panel>}
    <Panel title="Session events" action={<Link to="/alerts"><TextLink>Open Event Log</TextLink></Link>}>
      {connection === 'unavailable' && <div className="panel-content"><Message action={live &&
        <Button variant="quiet" onClick={() => retryConnection(attempt => attempt + 1)}>Reconnect feed</Button>}>
        The event stream disconnected.
      </Message></div>}
      {monitor.loading && !monitor.data ? <Skeleton label="Loading monitoring status" />
        : events.length && live ? <div className="table-scroll" role="region" aria-label="Session events" tabIndex={0}>
          <table><thead><tr><th scope="col">Frame</th><th scope="col">Prediction</th><th scope="col">Confidence</th><th scope="col">Time</th></tr></thead>
            <tbody>{events.map((item, index) => <tr key={String(item.frame) + '-' + index}>
              <td className="mono">{formatNumber(item.frame)}</td><td><Status tone={classTone(item.label)}>{item.label}</Status></td>
              <td className="mono">{formatScore(item.score)}</td><td className="mono">{formatTime(item.timestamp)}</td>
            </tr>)}</tbody></table>
        </div> : <Empty title={connection === 'connected' ? 'Waiting for model events' : 'No session events'} icon={<Activity size={22} />} />}
    </Panel>
  </div>;
}
