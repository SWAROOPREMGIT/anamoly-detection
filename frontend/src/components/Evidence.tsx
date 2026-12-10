import { BarChart3, ScatterChart, LineChart } from 'lucide-react';
import { formatNumber, formatScore, unavailable } from '../utils/formatters';
import { type Evaluation, metricNames, type MetricName } from '../research/artifacts';
import { EvaluationCurve, RocChart } from './charts';
import { Details, Empty, Metric, Status } from './ui';

const available = (row: Evaluation, key: MetricName) => row.metrics[key] !== undefined;

export function ResearchEvidence({ evidence }: { evidence?: Evaluation }) {
  if (!evidence) return <Empty title="Evaluation unavailable" description="Import a measured evaluation report in the Model Laboratory."
    icon={<BarChart3 size={22} />} />;
  const metrics = (Object.keys(metricNames) as MetricName[]).filter(key => available(evidence, key));
  return <div className="evidence compact-stack">
    <div className="inline-between"><strong>{evidence.dataset}</strong>
      <Status tone={evidence.kind === 'validation' ? 'success' : 'neutral'}>
        {evidence.kind === 'validation' ? 'Imported validation' : 'Synthetic verification'}
      </Status>
    </div>
    <Details items={[
      { label: 'Evaluation split', value: evidence.split },
      { label: 'Samples', value: formatNumber(evidence.samples), mono: true },
      { label: 'Checkpoint', value: evidence.checkpoint ?? unavailable, mono: true },
    ]} />
    {evidence.kind === 'validation' && !!metrics.length && <div className="metric-grid evaluation-metrics">
      {metrics.map(key => <Metric key={key} label={metricNames[key]} value={formatScore(evidence.metrics[key])} />)}
    </div>}
    {evidence.latency && <Details items={[
      { label: 'Median reported latency', value: evidence.latency.medianMs.toFixed(2) + ' ms', mono: true },
      { label: 'Measurement setup', value: evidence.latency.hardware + ' · ' + evidence.latency.precision + ' · batch ' + evidence.latency.batchSize },
    ]} />}
    {evidence.kind === 'synthetic' && <p className="small">Generated inputs verify software behavior. Validation scores require a benchmark split.</p>}
    {evidence.kind === 'validation' && (evidence.history.length > 0 || evidence.confusion || evidence.roc.length > 1) &&
      <details className="technical"><summary>Open evaluation charts</summary>
        <div className="compact-stack technical-body">
          {evidence.history.some(row => row.trainLoss !== null || row.validationLoss !== null) && <>
            <h3><LineChart size={16} aria-hidden /> Loss by epoch</h3>
            <EvaluationCurve rows={evidence.history} kind="loss" />
          </>}
          {evidence.history.some(row => row.trainAccuracy !== null || row.validationAccuracy !== null) && <>
            <h3><LineChart size={16} aria-hidden /> Accuracy by epoch</h3>
            <EvaluationCurve rows={evidence.history} kind="accuracy" />
          </>}
          {evidence.history.length > 0 && <details className="chart-alternative"><summary>View training history data</summary>
            <div className="table-scroll" role="region" tabIndex={0} aria-label="Training history data"><table><thead><tr>
              <th scope="col">Epoch</th><th scope="col">Train loss</th><th scope="col">Validation loss</th>
              <th scope="col">Train accuracy</th><th scope="col">Validation accuracy</th>
            </tr></thead><tbody>{evidence.history.map((row, index) => <tr key={row.epoch + '-' + index}>
              <td>{row.epoch}</td><td>{row.trainLoss?.toFixed(4) ?? unavailable}</td><td>{row.validationLoss?.toFixed(4) ?? unavailable}</td>
              <td>{formatScore(row.trainAccuracy)}</td><td>{formatScore(row.validationAccuracy)}</td>
            </tr>)}</tbody></table></div></details>}
          {evidence.confusion && <>
            <h3>Confusion matrix</h3>
            <div className="table-scroll" role="region" tabIndex={0} aria-label="Confusion matrix">
              <table><thead><tr><th scope="col">Actual / predicted</th>{evidence.confusion.labels.map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
                <tbody>{evidence.confusion.labels.map((label, row) => <tr key={label}><th scope="row">{label}</th>
                  {evidence.confusion?.counts[row].map((value, column) => <td key={column} className="mono">{formatNumber(value)}</td>)}</tr>)}</tbody>
              </table>
            </div>
          </>}
          {evidence.roc.length > 1 && <>
            <h3><ScatterChart size={16} aria-hidden /> ROC curve</h3>
            <RocChart rows={evidence.roc} />
            <details className="chart-alternative"><summary>View ROC data</summary>
              <div className="table-scroll" role="region" tabIndex={0} aria-label="ROC data"><table><thead><tr>
                <th scope="col">False positive rate</th><th scope="col">True positive rate</th>
              </tr></thead><tbody>{evidence.roc.map((point, index) => <tr key={index}>
                <td className="mono">{formatScore(point.fpr)}</td><td className="mono">{formatScore(point.tpr)}</td>
              </tr>)}</tbody></table></div></details>
          </>}
        </div>
      </details>}
  </div>;
}
