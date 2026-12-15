import { FileVideo } from 'lucide-react';
import type { Analysis } from '../api/contracts';
import { isModelResult } from '../api/adapters';
import { classTone, formatScore, formatTime, unavailable } from '../utils/formatters';
import { Button, Status } from './ui';

export function analysisLabel(record: Analysis) {
  if (isModelResult(record)) return record.label ?? 'Unavailable';
  if (record.status === 'failed') return 'Failed';
  return record.modelLoaded === false ? 'Heuristic fallback' : 'Result unavailable';
}

export function AnalysisTable({ rows, open }: { rows: Analysis[]; open?: (record: Analysis) => void }) {
  return <div className="table-scroll" role="region" tabIndex={0} aria-label="Analysis records">
    <table>
      <thead><tr><th scope="col">Video</th><th scope="col">Classification</th><th scope="col" className="desktop-cell">Confidence</th>
        <th scope="col" className="desktop-cell">Analyzed at</th>{open && <th scope="col"><span className="visually-hidden">Details</span></th>}</tr></thead>
      <tbody>{rows.map(record => <tr key={record.id}>
        <td><div className="table-file analysis-filename" title={record.filename ?? undefined}><FileVideo size={16} aria-hidden />
          <span>{record.filename ?? 'Untitled clip'}</span></div></td>
        <td><Status tone={isModelResult(record) ? classTone(record.label) : record.status === 'failed' ? 'danger' : 'neutral'}>
          {analysisLabel(record)}
        </Status></td>
        <td className="mono desktop-cell">{isModelResult(record) ? formatScore(record.score) : unavailable}</td>
        <td className="mono desktop-cell">{formatTime(record.timestamp)}</td>
        {open && <td className="table-end"><Button variant="quiet" aria-label={'View ' + (record.filename ?? 'analysis')} onClick={() => open(record)}>View</Button></td>}
      </tr>)}</tbody>
    </table>
  </div>;
}
