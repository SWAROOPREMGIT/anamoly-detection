import { useEffect, useRef, useState } from 'react';
import { XCircle, Clapperboard, FileVideo, ScanLine, Trash2, Upload } from 'lucide-react';
import { usePreferences } from '../providers/Preferences';
import { errorMessage, useAction, useQuery } from '../hooks/useQuery';
import { Confirm, Button, Details, Empty, Message, Modal, PageHeader, Panel, Skeleton } from '../components/ui';
import { AnalysisTable, analysisLabel } from '../components/AnalysisTable';
import { isModelResult } from '../api/adapters';
import type { Analysis, IntrusionZone, PoseAnalysis } from '../api/contracts';
import { validateVideo, videoExtensions } from '../features/videoUpload';
import { classTone, formatBytes, formatClipDuration, formatNumber, formatScore, formatSeconds, formatTime,
  orderedResults, unavailable } from '../utils/formatters';

type Phase = { state: 'idle' } | { state: 'uploading'; percent: number | null } | { state: 'processing' };

function AnalysisResult({ record, model, demo }: { record: Analysis; model: string | null; demo: boolean }) {
  const verified = isModelResult(record);
  return <div className="result-content">
    <div className="result-summary">
      <div><span className="result-label">{demo ? 'Example classification' : 'Clip classification'}</span>
        <h3>{analysisLabel(record)}</h3></div>
      {verified && <span className={'result-score mono tone-' + classTone(record.label)}>{formatScore(record.score)}</span>}
    </div>
    {!verified && <Message>
      {record.modelLoaded === false ? 'This record came from the backend’s fallback. A model score is unavailable.'
        : record.status === 'failed' ? 'The backend did not complete this analysis.' : 'The backend did not return a confirmed model prediction.'}
    </Message>}
    <Details items={[
      { label: 'Model', value: verified ? model ?? unavailable : unavailable },
      { label: 'Frames analyzed', value: formatNumber(record.frames), mono: true },
      { label: 'Sequences', value: formatNumber(record.sequences), mono: true },
      { label: 'Processing time', value: formatSeconds(record.elapsed), mono: true },
      { label: 'Analyzed at', value: formatTime(record.timestamp), mono: true },
    ]} />
    {(record.clip.fps !== null || record.clip.duration !== null || record.clip.width) && <details className="technical">
      <summary>Clip metadata</summary><Details items={[
        { label: 'Clip duration', value: formatClipDuration(record.clip.duration), mono: true },
        { label: 'Frame rate', value: record.clip.fps === null ? unavailable : record.clip.fps + ' fps', mono: true },
        { label: 'Resolution', value: record.clip.width && record.clip.height ? record.clip.width + ' × ' + record.clip.height : unavailable, mono: true },
      ]} />
    </details>}
    {verified && record.predictions.length > 0 && <div className="score-list">
      <h3>Class probabilities</h3>
      {record.predictions.map(item => <div className="score-row" key={item.label}>
        <span>{item.label}</span>
        {item.score !== null && <progress value={item.score} max={1} aria-label={item.label + ' probability'} />}
        <span className="mono">{formatScore(item.score)}</span>
      </div>)}
    </div>}
    <p className="small">{demo ? 'This example is generated. The selected clip was not uploaded or classified.'
      : 'A clip-level estimate can be wrong. Review the footage and surrounding context before drawing conclusions.'}</p>
  </div>;
}

export default function Detection() {
  const { api, demo, status, health } = usePreferences();
  const history = useQuery(api.results);
  const model = useQuery(api.model);
  const input = useRef<HTMLInputElement>(null);
  const request = useRef<AbortController | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [metadata, setMetadata] = useState<{ duration: number | null; width: number; height: number } | null>(null);
  const [playbackError, setPlaybackError] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [phase, setPhase] = useState<Phase>({ state: 'idle' });
  const [validation, setValidation] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [result, setResult] = useState<Analysis | null>(null);
  const [poseResult, setPoseResult] = useState<PoseAnalysis | null>(null);
  const [mode, setMode] = useState<'auto' | 'two_stream' | 'convlstm' | 'fall' | 'intrusion'>('auto');
  const [inspected, setInspected] = useState<Analysis | null>(null);
  const [deleteId, setDeleteId] = useState<string | null>(null);
  const [shown, setShown] = useState(6);
  const [zoneDraft, setZoneDraft] = useState<IntrusionZone>({ x_min: 0.35, y_min: 0.25, x_max: 0.65, y_max: 0.95 });
  const [zoneSaving, setZoneSaving] = useState(false);
  const [zoneMessage, setZoneMessage] = useState<string | null>(null);
  const deletion = useAction();
  const busy = phase.state !== 'idle';
  const isPoseMode = mode === 'fall' || mode === 'intrusion';
  const ready = isPoseMode ? (!demo && !!health.data) : (status.data?.modelLoaded === true && (demo || !!health.data));
  const rows = orderedResults(history.data ?? []);
  const notes = demo ? 'The fixture returns an example without uploading the clip.' : 'Your clip stays on this device until you click Analyze video.';

  useEffect(() => {
    if (!file) { setPreview(null); return; }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);
  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => {
    if (demo || !health.data || !api.intrusionZone || mode !== 'intrusion') return;
    const controller = new AbortController();
    void api.intrusionZone(controller.signal).then(z => {
      if (!controller.signal.aborted) setZoneDraft(z);
    }).catch(() => {});
    return () => controller.abort();
  }, [api, demo, health.data, mode]);

  async function saveZone() {
    if (!api.updateIntrusionZone || zoneSaving) return;
    setZoneSaving(true); setZoneMessage(null); setError(null);
    const controller = new AbortController();
    try {
      const updated = await api.updateIntrusionZone(zoneDraft, controller.signal);
      setZoneDraft(updated);
      setZoneMessage('Restricted zone updated.');
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setZoneSaving(false);
    }
  }

  function clear() {
    setFile(null); setMetadata(null); setPlaybackError(false); setResult(null); setPoseResult(null);
    setError(null); setNotice(null); setValidation(null);
    if (input.current) input.current.value = '';
  }

  function choose(files: FileList | null) {
    if (!files?.length || request.current) return;
    if (files.length !== 1) { setValidation('Choose one video at a time.'); return; }
    const selected = files[0];
    const reason = validateVideo(selected);
    if (reason) { setValidation(reason); return; }
    clear();
    setFile(selected);
  }

  async function analyze() {
    if (!file || !ready || request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setNotice(null); setValidation(null); setError(null); setResult(null); setPoseResult(null);
    setPhase(demo ? { state: 'processing' } : { state: 'uploading', percent: null });
    try {
      const updateProgress = (percent: number | null) => {
        if (controller.signal.aborted) return;
        setPhase(demo || percent === 100 ? { state: 'processing' } : { state: 'uploading', percent });
      };
      if (isPoseMode && api.analyzePose) {
        const pose = await api.analyzePose(file, mode, controller.signal, updateProgress);
        if (!controller.signal.aborted) { setPoseResult(pose); history.reload(); }
      } else {
        const uploadMode = mode === 'two_stream' || mode === 'convlstm' ? mode : undefined;
        const analysis = await api.analyze(file, controller.signal, updateProgress, uploadMode);
        if (!controller.signal.aborted) { setResult(analysis); history.reload(); }
      }
    } catch (cause) {
      if (!controller.signal.aborted) setError(errorMessage(cause));
    } finally {
      if (request.current === controller) request.current = null;
      if (!controller.signal.aborted) setPhase({ state: 'idle' });
    }
  }

  function cancel() {
    request.current?.abort();
    request.current = null;
    setPhase({ state: 'idle' });
    setNotice(demo ? 'Example canceled.' : 'Request canceled. The backend may still finish if it received the clip.');
  }

  const selectButton = <Button variant={file ? 'secondary' : 'primary'} disabled={busy} onClick={() => input.current?.click()}>
    <Upload size={16} aria-hidden />{file ? 'Choose another file' : 'Choose video'}
  </Button>;

  return <div className="stack">
    <PageHeader title="Video Analysis" description="Upload an authorized clip for offline classification." />
    {!ready && !demo && <Message tone={status.data?.modelLoaded === false ? 'warning' : 'neutral'}
      action={<Button variant="quiet" onClick={() => status.reload()}>Check status</Button>}>
      {status.data?.modelLoaded === false ? 'The backend is online. Load a checkpoint to analyze clips.'
        : status.loading ? 'Checking the serving model…' : 'Model availability could not be confirmed.'}
    </Message>}
    <div className="two-columns analysis-grid">
      <Panel title="Input clip" description={notes}>
        <div className="panel-content compact-stack">
          <input type="file" className="visually-hidden" tabIndex={-1} ref={input} aria-label="Video file"
            accept={videoExtensions.join(',')} disabled={busy} onChange={event => choose(event.target.files)} />
          {file ? <>
            <div className="video-preview">
              {preview && !playbackError ? <video key={preview} src={preview} aria-label="Local clip preview" controls playsInline preload="metadata"
                onError={() => setPlaybackError(true)} onLoadedMetadata={event => {
                  const video = event.currentTarget;
                  setMetadata({ duration: Number.isFinite(video.duration) ? video.duration : null,
                    width: video.videoWidth, height: video.videoHeight });
                }} /> : <Empty title="Local preview unavailable" icon={<FileVideo size={23} />}
                  description="Playback depends on browser codec support." />}
            </div>
            <div className="clip-file"><FileVideo size={18} aria-hidden /><div><strong>{file.name}</strong>
              <p className="mono">{formatBytes(file.size)} · {formatClipDuration(metadata?.duration ?? null)}
                {metadata?.width && metadata.height ? ' · ' + metadata.width + ' × ' + metadata.height : ''}</p></div>
              <Button variant="quiet" className="icon-button" aria-label="Remove selected video" disabled={busy} onClick={clear}><XCircle size={19} aria-hidden /></Button>
            </div>
          </> : <div className={'dropzone' + (dragging ? ' dropzone-active' : '')}
            onDragOver={event => { event.preventDefault(); if (!busy) setDragging(true); }}
            onDragLeave={event => { if (!(event.relatedTarget instanceof Node) || !event.currentTarget.contains(event.relatedTarget)) setDragging(false); }}
            onDrop={event => { event.preventDefault(); setDragging(false); choose(event.dataTransfer.files); }}>
            <div className="empty-icon" aria-hidden><Upload size={22} /></div>
            <h3>Drop a video here</h3>
            <p>MP4, AVI, MOV, MKV, WMV, FLV, WEBM · Up to 500 MB</p>
            {selectButton}
          </div>}
          {file && !demo && <label className="field"><span>Analysis mode</span>
            <select value={mode} disabled={busy} onChange={event => {
              const value = event.target.value;
              if (value === 'auto' || value === 'two_stream' || value === 'convlstm' || value === 'fall' || value === 'intrusion') {
                setMode(value);
              }
            }}>
              <option value="auto">Default (Serving model)</option>
              <option value="two_stream">Two-Stream PyTorch (Fight / NonFight)</option>
              <option value="convlstm">ConvLSTM (4-class)</option>
              <option value="fall">Experimental Fall (MediaPipe Pose)</option>
              <option value="intrusion">Experimental Intrusion (MediaPipe Pose)</option>
            </select>
          </label>}
          {file && !demo && mode === 'intrusion' && <div className="compact-stack" style={{ padding: '10px 12px', border: '1px solid var(--border)', borderRadius: 'var(--radius)' }}>
            <div className="inline-between">
              <strong style={{ fontSize: '12px' }}>Restricted zone (normalized 0–1)</strong>
              <Button variant="quiet" disabled={busy || zoneSaving} onClick={() => void saveZone()}>
                {zoneSaving ? 'Saving…' : 'Apply zone'}
              </Button>
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, minmax(0, 1fr))', gap: '8px' }}>
              {(['x_min', 'y_min', 'x_max', 'y_max'] as const).map(key => <label key={key} className="field">
                <span style={{ fontSize: '11px' }}>{key}</span>
                <input className="input mono" type="number" step="0.05" min="0" max="1" disabled={busy || zoneSaving}
                  value={zoneDraft[key]} onChange={event => {
                    const num = Number(event.target.value);
                    if (Number.isFinite(num)) setZoneDraft(prev => ({ ...prev, [key]: num }));
                  }} />
              </label>)}
            </div>
            {zoneMessage && <Message tone="success">{zoneMessage}</Message>}
          </div>}
          {validation && <Message tone="danger">{validation}</Message>}
          {error && <Message tone="danger">{error}</Message>}
          {notice && <Message>{notice}</Message>}
          {file && <div className="inline">
            <Button variant="primary" disabled={!ready || busy || !!validation} onClick={() => void analyze()}>
              <ScanLine size={17} aria-hidden />{busy ? 'Analyzing…' : 'Analyze video'}
            </Button>
            {busy ? <Button onClick={cancel}>Cancel request</Button> : selectButton}
          </div>}
          {busy && <div className="upload-progress" role="status">
            <span>{phase.state === 'uploading' ? 'Uploading clip' : demo ? 'Preparing fixture result' : 'Processing clip on the backend'}</span>
            <progress aria-label="Upload and processing progress" max={100}
              value={phase.state === 'uploading' && phase.percent !== null ? phase.percent : undefined} />
            {phase.state === 'uploading' && phase.percent !== null && <span className="mono">{phase.percent}%</span>}
          </div>}
        </div>
      </Panel>
      <Panel title="Classification result" description="Clip-level prediction and analysis details.">
        <div className="panel-content">
          <span className="visually-hidden" role="status">{result ? 'Analysis finished. ' + analysisLabel(result) : poseResult ? 'Analysis finished. ' + poseResult.detectionType : ''}</span>
          {result ? <AnalysisResult record={result} model={model.data?.name ?? null} demo={demo} />
            : poseResult ? <div className="result-content">
              <div className="result-summary">
                <div><span className="result-label">Experimental pose analysis</span>
                  <h3>{poseResult.detected ? `${poseResult.detectionType} detected` : `No ${poseResult.detectionType.toLowerCase()} detected`}</h3></div>
              </div>
              <Message tone="warning">Experimental prototype ({poseResult.model ?? 'MediaPipe PoseLandmarker Lite'}). Not a validated safety-critical detector; no synthetic confidence score is reported.</Message>
              <Details items={[
                { label: 'Method', value: poseResult.method ?? unavailable },
                { label: 'Frames analyzed', value: formatNumber(poseResult.framesAnalyzed), mono: true },
                { label: 'Events flagged', value: formatNumber(poseResult.events.length), mono: true },
                { label: 'Alerts recorded', value: formatNumber(poseResult.alertsCount), mono: true },
                { label: 'Event timestamps', value: poseResult.events.length ? poseResult.events.map(e => e.timestampSeconds !== null ? `${e.timestampSeconds}s` : '—').join(', ') : 'None', mono: true },
              ]} />
            </div>
            : <Empty title={busy ? 'Analysis is running' : 'Waiting for a clip'}
              description={busy ? 'The submitted result will appear here.' : 'Choose a clip and start an analysis to see its result.'}
              icon={<ScanLine size={23} />} />}
        </div>
      </Panel>
    </div>
    <Panel title="Analysis history" description="Review previous runs and their recorded status.">
      {history.error ? <div className="panel-content"><Message tone="danger" action={<Button onClick={() => history.reload()}>Retry</Button>}>{history.error}</Message></div>
        : history.loading && !history.data ? <Skeleton label="Loading analysis history" />
        : rows.length ? <><AnalysisTable rows={rows.slice(0, shown)} open={setInspected} />
          {rows.length > shown && <div className="table-footer"><Button onClick={() => setShown(value => value + 6)}>Show more</Button></div>}</>
        : <Empty title="No analysis history" icon={<Clapperboard size={22} />} />}
    </Panel>
    {inspected && deleteId === null && <Modal title="Analysis details" dismiss={() => setInspected(null)} drawer>
      <p className="break-text">{inspected.filename ?? 'Untitled clip'}</p>
      <AnalysisResult record={inspected} model={demo ? model.data?.name ?? null : null} demo={demo} />
      <div className="dialog-actions"><Button variant="danger" onClick={() => { deletion.clearError(); setDeleteId(inspected.id); }}>
        <Trash2 size={16} aria-hidden />Delete result</Button></div>
    </Modal>}
    {deleteId && <Confirm title="Delete analysis result" description="This removes the stored analysis record."
      action="Delete result" busy={deletion.busy} error={deletion.error} dismiss={() => setDeleteId(null)}
      confirm={() => void deletion.run(async signal => {
        await api.removeResult(deleteId, signal);
        if (!signal.aborted) {
          if (result?.id === deleteId) setResult(null);
          setDeleteId(null); setInspected(null); history.reload();
        }
      })} />}
  </div>;
}
