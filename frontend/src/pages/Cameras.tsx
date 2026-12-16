import { useState, type FormEvent } from 'react';
import { Camera, Pencil, Play, Plus, RefreshCw, Trash2 } from 'lucide-react';
import { Link } from 'react-router-dom';
import { usePreferences } from '../providers/Preferences';
import { useAction, useQuery } from '../hooks/useQuery';
import type { Source, SourceProbe, SourceType } from '../api/contracts';
import { Button, Confirm, Empty, Message, Modal, PageHeader, Panel, Skeleton, Status, TextLink } from '../components/ui';
import { formatTime } from '../utils/formatters';

const typeNames = { webcam: 'Webcam', rtsp: 'RTSP', ip: 'IP camera' };
function validAddress(value: string, type: SourceType) {
  if (type === 'webcam') return /^\d+$/.test(value);
  try {
    const parsed = new URL(value);
    return parsed.hostname.length > 0 && (type === 'rtsp' ? ['rtsp:', 'rtsps:'] : ['http:', 'https:', 'rtsp:', 'rtsps:']).includes(parsed.protocol);
  } catch { return false; }
}

export default function Cameras() {
  const { api, demo, health } = usePreferences();
  const cameras = useQuery(api.sources);
  const action = useAction();
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<Source | null>(null);
  const [selected, setSelected] = useState<Source | null>(null);
  const [name, setName] = useState('');
  const [url, setUrl] = useState('');
  const [type, setType] = useState<SourceType>('webcam');
  const [formError, setFormError] = useState<string | null>(null);
  const [probe, setProbe] = useState<{ source: Source; result: SourceProbe } | null>(null);

  function openAdd() {
    setName(''); setUrl(''); setType('webcam'); setEditing(null); setFormOpen(true);
    setFormError(null); action.clearError();
  }
  function openEdit(camera: Source) {
    setName(camera.name); setUrl(camera.url ?? ''); setType(camera.type ?? 'webcam');
    setEditing(camera); setFormOpen(true); setFormError(null); action.clearError();
  }
  function closeForm() {
    if (!action.busy) { setFormOpen(false); setEditing(null); }
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    if (!name.trim() || !validAddress(url.trim(), type)) {
      setFormError(type === 'webcam' ? 'Enter a name and a numeric backend camera index.' : 'Enter a name and a URL matching the source type.');
      return;
    }
    setFormError(null);
    const draft = { name: name.trim(), url: url.trim(), type };
    void action.run(async signal => {
      if (editing) await api.editSource(editing.id, draft, signal);
      else await api.addSource(draft, signal);
      if (!signal.aborted) { setFormOpen(false); setEditing(null); cameras.reload(); }
    });
  }

  return <div className="stack">
    <PageHeader title="Monitoring sources" description="Add the CCTV, RTSP or webcam sources you want to monitor."
      action={<Button variant="primary" onClick={openAdd} disabled={action.busy || (!demo && !health.data)}><Plus size={17} aria-hidden />Add source</Button>} />
    <Panel title="Configured sources" action={<Link to="/monitoring"><TextLink>Monitoring</TextLink></Link>}>
      {!formOpen && !selected && action.error && <div className="panel-content"><Message tone="danger">{action.error}</Message></div>}
      {probe && <div className="panel-content compact-stack">
        <Message tone={probe.result.status === 'connected' ? 'success' : 'neutral'}>
          <strong>{probe.source.name}: {probe.result.status}</strong>
          {probe.result.detail ? ' - ' + probe.result.detail : ' - The source responded successfully.'}
        </Message>
        {probe.result.status === 'connected' && <Link to={'/monitoring?source=' + encodeURIComponent(probe.source.id)}>
          <TextLink>Open in Monitoring</TextLink>
        </Link>}
      </div>}
      {cameras.error ? <div className="panel-content"><Message tone="danger" action={<Button onClick={() => cameras.reload()}>Retry</Button>}>{cameras.error}</Message></div>
        : cameras.loading && !cameras.data ? <Skeleton label="Loading configured sources" />
        : cameras.data?.length ? <div className="table-scroll" role="region" tabIndex={0} aria-label="Configured monitoring sources">
          <table><thead><tr><th scope="col">Name</th><th scope="col">Type</th><th scope="col">Address</th><th scope="col">Status</th><th scope="col">Last checked</th>
            <th scope="col"><span className="visually-hidden">Source actions</span></th></tr></thead>
            <tbody>{cameras.data.map(camera => <tr key={camera.id}>
              <td>{camera.name}</td><td>{camera.type ? typeNames[camera.type] : 'Unknown'}</td>
              <td className="mono">{camera.url ?? '—'}</td>
              <td><Status tone={camera.status === 'connected' ? 'success' : 'neutral'}>{camera.status ?? 'Unknown'}</Status></td>
              <td className="mono">{formatTime(camera.lastChecked)}</td>
              <td className="table-end"><div className="source-actions">
                <Link to={'/monitoring?source=' + encodeURIComponent(camera.id)} className="button button-quiet">
                  <Play size={15} aria-hidden />Monitor</Link>
                <Button variant="quiet" disabled={action.busy || demo || !health.data} onClick={() => void action.run(async signal => {
                  const result = await api.probeSource(camera.id, signal);
                  if (!signal.aborted) { setProbe({ source: camera, result }); cameras.reload(); }
                })}><RefreshCw size={15} aria-hidden />Check</Button>
                <Button variant="quiet" className="icon-button" aria-label={'Edit ' + camera.name} disabled={action.busy}
                  onClick={() => openEdit(camera)}><Pencil size={15} aria-hidden /></Button>
                <Button variant="quiet" className="icon-button" aria-label={'Delete ' + camera.name} disabled={action.busy}
                  onClick={() => { action.clearError(); setSelected(camera); }}><Trash2 size={17} aria-hidden /></Button>
              </div></td>
            </tr>)}</tbody>
          </table></div> : <Empty title="No saved sources" icon={<Camera size={22} />} />}
    </Panel>
    {formOpen && <Modal title={editing ? 'Edit monitoring source' : 'Add monitoring source'} dismiss={closeForm}>
      <form onSubmit={submit} className="compact-stack">
        <label className="field"><span>Source name</span><input className="input" value={name} required
          onChange={event => { setName(event.target.value); setFormError(null); }} /></label>
        <label className="field"><span>Source type</span><select value={type} onChange={event => {
          const value = event.target.value;
          if (value === 'webcam' || value === 'rtsp' || value === 'ip') setType(value);
          setUrl(''); setFormError(null);
        }}><option value="webcam">Webcam</option><option value="rtsp">RTSP</option><option value="ip">IP camera</option></select></label>
        <label className="field"><span>{type === 'webcam' ? 'Backend camera index' : 'CCTV / camera URL'}</span>
          <input className="input" type={type === 'webcam' ? 'text' : 'url'} inputMode={type === 'webcam' ? 'numeric' : 'url'}
            value={url} autoComplete="off" required placeholder={type === 'webcam' ? '0' : 'rtsp://user:pass@192.168.1.20:554/stream'}
            onChange={event => { setUrl(event.target.value); setFormError(null); }} /></label>
        {(formError || action.error) && <Message tone="danger">{formError ?? action.error}</Message>}
        <div className="dialog-actions"><Button onClick={closeForm} disabled={action.busy}>Cancel</Button>
          <Button variant="primary" type="submit" disabled={action.busy}>{action.busy ? 'Saving…' : editing ? 'Save changes' : 'Save source'}</Button></div>
      </form>
    </Modal>}
    {selected && <Confirm title="Delete source" action="Delete source" description={'Remove “' + selected.name + '” from saved monitoring sources?'}
      dismiss={() => setSelected(null)} busy={action.busy} error={action.error} confirm={() => void action.run(async signal => {
        await api.removeSource(selected.id, signal);
        if (!signal.aborted) { setSelected(null); setProbe(null); cameras.reload(); }
      })} />}
  </div>;
}
