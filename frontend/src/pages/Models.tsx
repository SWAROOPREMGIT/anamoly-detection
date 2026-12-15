import { useRef, useState } from 'react';
import { ArrowRight, FileUp, FlaskConical } from 'lucide-react';
import { usePreferences } from '../providers/Preferences';
import { errorMessage, useQuery } from '../hooks/useQuery';
import { areComparable, metricNames, parseEvaluation, type MetricName, type ModelId } from '../research/artifacts';
import { models, r3dStages } from '../research/models';
import { formatNumber, formatScore } from '../utils/formatters';
import { Button, Details, Message, PageHeader, Panel, Status, Tabs } from '../components/ui';
import { ResearchEvidence } from '../components/Evidence';

export default function Models() {
  const { api, demo, evaluations, addEvaluation, removeEvaluation } = usePreferences();
  const backend = useQuery(api.model);
  const input = useRef<HTMLInputElement>(null);
  const reading = useRef(false);
  const [selected, setSelected] = useState<ModelId>('r3d-18');
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const name = models.find(model => model.value === selected)?.label ?? 'Model';
  const evidence = evaluations.find(item => item.model === selected && item.kind === 'validation');
  const smoke = evaluations.find(item => item.model === selected && item.kind === 'synthetic');
  const comparable = evidence ? [evidence, ...evaluations.filter(item => item.model !== selected && areComparable(evidence, item))] : [];
  const convlstm = !demo && backend.data?.kind?.includes('ConvLSTM') ? backend.data : null;

  async function importReport(file: File | undefined) {
    if (!file || reading.current) return;
    setError(null); setNotice(null);
    if (!file.name.toLowerCase().endsWith('.json') || file.size > 512 * 1024) {
      setError('Choose a JSON report no larger than 512 KB.'); return;
    }
    reading.current = true;
    try {
      const evaluation = parseEvaluation(JSON.parse(await file.text()));
      addEvaluation(evaluation);
      setSelected(evaluation.model);
      setNotice('Loaded the ' + evaluation.kind + ' report for ' + (models.find(model => model.value === evaluation.model)?.label ?? 'the model') + '.');
    } catch (cause) {
      setError(cause instanceof SyntaxError ? 'This file does not contain valid JSON.' : errorMessage(cause));
    } finally {
      reading.current = false;
    }
  }

  return <div className="stack">
    <PageHeader title="Model Laboratory" description="Inspect the team’s architectures, readiness, and evaluation evidence."
      action={<><input type="file" className="visually-hidden" tabIndex={-1} aria-label="Evaluation JSON file" accept=".json,application/json"
        ref={input} onChange={event => { const file = event.target.files?.[0]; event.target.value = ''; void importReport(file); }} />
        <Button variant="primary" onClick={() => input.current?.click()}><FileUp size={17} aria-hidden />Import evaluation</Button></>} />
    {error && <Message tone="danger">{error}</Message>}
    {notice && <Message tone="success">{notice}</Message>}
    <Tabs id="model" options={models} selected={selected} select={setSelected} label="Research architecture" />
    <section id="model-panel" aria-labelledby={'model-' + selected} role="tabpanel" tabIndex={0} className="stack model-panel">
      {selected === 'r3d-18' ? <>
        <div className="overview-panels model-intro">
          <Panel title="R3D-18" description="Spatiotemporal residual network" className="architecture-intro">
            <div className="panel-content">
              <p>3D convolutions learn appearance and change across adjacent frames. A Kinetics-400 backbone feeds a binary classifier for short RGB clips.</p>
              <div className="inline model-status"><Status tone="success">Synthetic verification complete</Status>
                <Status tone="warning">RWF-2000 training pending</Status></div>
            </div>
          </Panel>
          <Panel title="Model specification" className="model-spec">
            <div className="panel-content"><Details items={[
              { label: 'Clip shape', value: '3 × 16 × 112 × 112', mono: true },
              { label: 'Parameters', value: '33,167,298', mono: true },
              { label: 'Labels', value: 'NonFight, Fight' },
              { label: 'Serving integration', value: 'Pending' },
            ]} /></div>
          </Panel>
        </div>
        <Panel title="Architecture" description="From an RGB clip to a binary prediction.">
          <div className="panel-content">
            <ol className="pipeline" aria-label="R3D-18 inference stages">
              {r3dStages.map((stage, index) => <li key={stage.title}>
                <span className="pipeline-icon"><stage.icon size={19} aria-hidden /></span>
                <strong>{stage.title}</strong><span>{stage.detail}</span>
                {index < r3dStages.length - 1 && <ArrowRight className="pipeline-arrow" size={13} aria-hidden />}
              </li>)}
            </ol>
            <details className="technical"><summary>Training and verification details</summary>
              <div className="technical-body compact-stack">
                <p>The baseline uses a two-epoch head warm-up, then fine-tunes layer4 with AdamW at 0.0001, dropout 0.3, and validation F1 for checkpoint selection.</p>
                <p>Verified with generated tensors on CPU and Apple MPS. The same generated batch and checkpoint measured a median FP32 forward pass of 223.49 ms on CPU and 141.28 ms on Apple M3 MPS (batch size 1, 5 warm-ups, 25 measured passes).</p>
                <p>Weight initialization uses Kinetics-400. Benchmark validation, trained checkpoint metadata, and real-video measurements are pending the authorized dataset.</p>
              </div>
            </details>
          </div>
        </Panel>
      </> : <div className="overview-panels model-intro">
        <Panel title={selected === 'convlstm' ? 'ConvLSTM' : 'Two-stream ResNet-18'}
          description={selected === 'convlstm' ? 'Spatial features with recurrent temporal state' : 'RGB and optical flow probability fusion'}>
          <div className="panel-content compact-stack">
            <p>{selected === 'convlstm' ? 'ConvLSTM2D layers process sequences of RGB frames. This architecture is wired to the Flask service on main.'
              : 'Two ResNet-18 classifiers process RGB and optical flow inputs. Their softmax distributions are combined with configuration-defined fusion weights.'}</p>
            <div className="inline"><Status tone={selected === 'convlstm' && convlstm?.loaded ? 'success' : 'neutral'}>
              {selected === 'two-stream' ? 'Implementation on team branch' : convlstm?.loaded ? 'Checkpoint loaded'
                : convlstm?.loaded === false ? 'Checkpoint unloaded' : 'Backend status unavailable'}
            </Status>{selected === 'two-stream' && <Status>Serving integration pending</Status>}</div>
          </div>
        </Panel>
        <Panel title="Model specification">
          <div className="panel-content"><Details items={selected === 'convlstm' ? [
            { label: 'Default clip shape', value: '16 × 64 × 64 × 3', mono: true },
            { label: 'Labels', value: convlstm?.classes.length ? convlstm.classes.join(', ') : 'Normal Activity, Fight, Fall, Intrusion' },
            { label: 'Parameters', value: formatNumber(convlstm?.parameters), mono: true },
          ] : [
            { label: 'RGB input', value: '3 image channels' },
            { label: 'Flow input', value: 'Checkpoint-configured channels' },
            { label: 'Scoring', value: 'Weighted softmax fusion' },
            { label: 'Comparable results', value: 'Awaiting team evaluation report' },
          ]} /></div>
        </Panel>
      </div>}
      <Panel title="Evaluation evidence" className="model-evidence" description={name + ' · Validation and checkpoint metadata.'}
        action={evidence && <Button variant="quiet" onClick={() => removeEvaluation(selected, 'validation')}>Clear report</Button>}>
        <div className="panel-content">{evidence ? <ResearchEvidence evidence={evidence} />
          : <Message>Evaluation unavailable. Import a measured report to view scores or compare models.</Message>}</div>
      </Panel>
      {smoke && <Panel title="Imported software verification" action={<Button variant="quiet" onClick={() => removeEvaluation(selected, 'synthetic')}>Clear report</Button>}>
        <div className="panel-content"><ResearchEvidence evidence={smoke} /></div>
      </Panel>}
      {comparable.length > 1 && <Panel title="Model comparison" description="Matching dataset, split fingerprint, sample count, and scoring protocol.">
        <div className="table-scroll" role="region" aria-label="Comparable model results" tabIndex={0}><table>
          <thead><tr><th scope="col">Model</th>{Object.entries(metricNames).map(([key, label]) => <th key={key} scope="col">{label}</th>)}</tr></thead>
          <tbody>{comparable.map(item => <tr key={item.model}><td>{models.find(model => model.value === item.model)?.label}</td>
            {(Object.keys(metricNames) as MetricName[]).map(key => <td key={key} className="mono">{formatScore(item.metrics[key])}</td>)}</tr>)}</tbody>
        </table></div>
      </Panel>}
      <p className="small"><FlaskConical size={16} aria-hidden /> Reports are read locally for this session. Use a versioned JSON report or an R3D-18 evaluation export.</p>
    </section>
  </div>;
}
