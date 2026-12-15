import { Area, AreaChart, Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { Evaluation, HistoryPoint } from '../research/artifacts';

const grid = 'var(--border)';
const label = 'var(--secondary)';
const text = 'var(--text)';
const accent = 'var(--accent)';
const secondary = 'var(--plot-secondary)';
const tooltip = { background: 'var(--raised)', border: '1px solid var(--border)', borderRadius: '6px', color: text, fontSize: '12px' };
const axis = { fill: label, fontSize: 11 };

interface ActivityRow { date: string; count: number; flagged: number }
type BarRow = { label: string; count: number };
const dayLabel = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', timeZone: 'UTC' });
const day = (value: string) => dayLabel.format(new Date(value + 'T00:00:00Z'));

export function ActivityChart({ data }: { data: ActivityRow[] }) {
  return <>
    <div className="chart-key" aria-label="Chart legend">
      <span><i />Completed</span><span><i className="key-secondary" />Flagged</span>
    </div>
    <div className="chart chart-activity" role="img" aria-label="Completed and flagged analyses by day">
      <ResponsiveContainer width="100%" height="100%" minWidth={1}>
        <AreaChart data={data} margin={{ top: 12, right: 8, bottom: 0, left: -20 }}>
          <CartesianGrid stroke={grid} vertical={false} />
          <XAxis dataKey="date" axisLine={false} tickLine={false} tick={axis} tickMargin={9} minTickGap={20} tickFormatter={day} />
          <YAxis axisLine={false} tickLine={false} tick={axis} allowDecimals={false} />
          <Tooltip contentStyle={tooltip} itemStyle={{ color: text }} labelStyle={{ color: label }} labelFormatter={day}
            cursor={{ stroke: secondary, strokeDasharray: '3 4' }} />
          <Area type="linear" dataKey="count" name="Completed" stroke={accent} fill="var(--plot-fill)"
            strokeWidth={2} isAnimationActive={false} dot={data.length === 1} activeDot={{ r: 4 }} />
          <Area type="linear" dataKey="flagged" name="Flagged" stroke={secondary} fill="none" strokeWidth={1.5}
            isAnimationActive={false} strokeDasharray="4 4" dot={data.length === 1} activeDot={{ r: 3 }} />
        </AreaChart>
      </ResponsiveContainer>
    </div>
    <details className="chart-alternative"><summary>View activity data</summary>
      <div className="table-scroll" role="region" tabIndex={0} aria-label="Activity data">
        <table><thead><tr><th scope="col">Date (UTC)</th><th scope="col">Completed</th><th scope="col">Flagged</th></tr></thead>
          <tbody>{data.map(row => <tr key={row.date}><td className="mono">{row.date}</td><td>{row.count}</td><td>{row.flagged}</td></tr>)}</tbody>
        </table>
      </div>
    </details>
  </>;
}

export function DistributionChart({ rows, title }: { rows: BarRow[]; title: string }) {
  return <>
    <div className="chart chart-distribution" role="img" aria-label={title}>
      <ResponsiveContainer width="100%" height="100%" minWidth={1}>
        <BarChart data={rows} layout="vertical" margin={{ left: 0, right: 14, top: 4, bottom: 0 }}>
          <CartesianGrid stroke={grid} horizontal={false} />
          <XAxis type="number" allowDecimals={false} axisLine={false} tickLine={false} tick={axis} />
          <YAxis type="category" dataKey="label" width={103} axisLine={false} tickLine={false} tick={axis} />
          <Tooltip contentStyle={tooltip} itemStyle={{ color: text }} cursor={{ fill: 'var(--surface)' }} />
          <Bar dataKey="count" name="Clips" fill={accent} maxBarSize={18} radius={[0, 3, 3, 0]} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
    <details className="chart-alternative"><summary>View distribution data</summary>
      <dl className="distribution-data">{rows.map(row => <div key={row.label}><dt>{row.label}</dt><dd className="mono">{row.count}</dd></div>)}</dl>
    </details>
  </>;
}

export function EvaluationCurve({ rows, kind }: { rows: HistoryPoint[]; kind: 'loss' | 'accuracy' }) {
  const loss = kind === 'loss';
  return <div className="chart chart-evaluation" role="img" aria-label={loss ? 'Training and validation loss by epoch' : 'Training and validation accuracy by epoch'}>
    <ResponsiveContainer width="100%" height="100%" minWidth={1}>
      <LineChart data={rows} margin={{ left: -16, right: 12, top: 6 }}>
        <CartesianGrid stroke={grid} vertical={false} />
        <XAxis dataKey="epoch" axisLine={false} tickLine={false} tick={axis} allowDecimals={false} />
        <YAxis axisLine={false} tickLine={false} tick={axis} />
        <Tooltip contentStyle={tooltip} itemStyle={{ color: text }} labelFormatter={epoch => 'Epoch ' + epoch} />
        <Line name="Train" type="linear" dataKey={loss ? 'trainLoss' : 'trainAccuracy'} stroke={accent} strokeWidth={2} isAnimationActive={false} />
        <Line name="Validation" type="linear" dataKey={loss ? 'validationLoss' : 'validationAccuracy'} stroke={secondary}
          strokeWidth={2} strokeDasharray="5 3" isAnimationActive={false} />
      </LineChart>
    </ResponsiveContainer>
  </div>;
}

export function RocChart({ rows }: { rows: Evaluation['roc'] }) {
  return <div className="chart chart-evaluation" role="img" aria-label="ROC curve, true positive rate by false positive rate">
    <ResponsiveContainer width="100%" height="100%" minWidth={1}>
      <LineChart data={rows} margin={{ left: -14, right: 14, top: 6 }}>
        <CartesianGrid stroke={grid} />
        <XAxis type="number" dataKey="fpr" domain={[0, 1]} tick={axis} axisLine={false} />
        <YAxis domain={[0, 1]} tick={axis} axisLine={false} />
        <Tooltip contentStyle={tooltip} itemStyle={{ color: text }} labelFormatter={value => 'False positive rate ' + value} />
        <Line dataKey="tpr" name="True positive rate" stroke={accent} strokeWidth={2} dot={false} isAnimationActive={false} />
      </LineChart>
    </ResponsiveContainer>
  </div>;
}
