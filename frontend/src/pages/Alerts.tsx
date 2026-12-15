import { useMemo, useState } from 'react';
import { Check, ChevronLeft, ChevronRight, FileText, Trash2 } from 'lucide-react';
import { usePreferences } from '../providers/Preferences';
import { useAction, useQuery } from '../hooks/useQuery';
import type { ReviewEvent } from '../api/contracts';
import { isModelResult } from '../api/adapters';
import { Button, Confirm, Details, Empty, Message, Modal, PageHeader, Panel, Skeleton, Status } from '../components/ui';
import { formatScore, formatTime, unavailable } from '../utils/formatters';

const pageSize = 8;
const severityOrder = { high: 3, medium: 2, low: 1 };
const severityTone = { high: 'danger', medium: 'warning', low: 'neutral' } as const;

export default function Alerts() {
  const { api, demo } = usePreferences();
  const events = useQuery(api.events);
  const results = useQuery(api.results);
  const action = useAction();
  const [search, setSearch] = useState('');
  const [severity, setSeverity] = useState('all');
  const [review, setReview] = useState('all');
  const [sort, setSort] = useState('newest');
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<ReviewEvent | null>(null);
  const [confirm, setConfirm] = useState(false);
  const predictors = useMemo(() => new Set((results.data ?? []).filter(isModelResult).map(row => row.id)), [results.data]);
  const verified = (item: ReviewEvent) => item.detectionId !== null && predictors.has(item.detectionId);
  const rows = useMemo(() => (events.data ?? []).filter(item => {
    const match = ((item.label ?? '') + ' ' + (item.filename ?? '')).toLowerCase().includes(search.trim().toLowerCase());
    const matchSeverity = severity === 'all' || item.severity === severity;
    const matchReview = review === 'all' || (review === 'reviewed' ? item.acknowledged === true : item.acknowledged === false);
    return match && matchSeverity && matchReview;
  }).sort((first, second) => {
    const newer = (Date.parse(second.timestamp ?? '') || 0) - (Date.parse(first.timestamp ?? '') || 0);
    if (sort === 'oldest') return -newer;
    if (sort === 'severity') return (second.severity ? severityOrder[second.severity] : 0) -
      (first.severity ? severityOrder[first.severity] : 0) || newer;
    return newer;
  }), [events.data, search, severity, review, sort]);

  const finalPage = Math.max(1, Math.ceil(rows.length / pageSize));
  const current = Math.min(page, finalPage);
  const first = (current - 1) * pageSize;
  const filter = (update: (value: string) => void, value: string) => { update(value); setPage(1); };
  const labelReview = (item: ReviewEvent) => item.acknowledged === true ? 'Acknowledged' : item.acknowledged === false ? 'Needs review' : 'Unknown';
  const open = (item: ReviewEvent) => { action.clearError(); setSelected(item); };
  function markReviewed(item: ReviewEvent) {
    void action.run(async signal => {
      const record = await api.acknowledge(item.id, signal);
      if (!signal.aborted) {
        setSelected(previous => previous?.id === item.id ? record : previous);
        events.reload();
      }
    });
  }

  return <div className="stack">
    <PageHeader title="Event Log" description="Review flagged events and acknowledge them after human verification."
      action={<Button onClick={() => { events.reload(); results.reload(); }}>Refresh events</Button>} />
    <Panel title="Event records" description={demo ? 'Synthetic events for review practice.' : 'Scores appear when a trained-model analysis can be matched to the event.'}>
      <div className="filters">
        <label className="field"><span>Search</span><input className="input" type="search" placeholder="Class or video" value={search}
          onChange={event => filter(setSearch, event.target.value)} /></label>
        <label className="field"><span>Severity</span><select value={severity} onChange={event => filter(setSeverity, event.target.value)}>
          <option value="all">All severities</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option>
        </select></label>
        <label className="field"><span>Review state</span><select value={review} onChange={event => filter(setReview, event.target.value)}>
          <option value="all">All states</option><option value="pending">Needs review</option><option value="reviewed">Acknowledged</option>
        </select></label>
        <label className="field"><span>Sort</span><select value={sort} onChange={event => filter(setSort, event.target.value)}>
          <option value="newest">Newest first</option><option value="oldest">Oldest first</option><option value="severity">Highest severity</option>
        </select></label>
      </div>
      {events.error ? <div className="panel-content"><Message tone="danger" action={<Button onClick={() => events.reload()}>Retry</Button>}>{events.error}</Message></div>
        : events.loading && !events.data ? <Skeleton label="Loading event records" />
        : rows.length ? <>
          <div className="table-scroll" role="region" aria-label="Event log records" tabIndex={0}><table>
            <thead><tr><th scope="col">Classification</th><th scope="col" className="desktop-cell">Recorded at</th><th scope="col" className="desktop-cell">Confidence</th><th scope="col" className="desktop-cell">Severity</th>
              <th scope="col">Review state</th><th scope="col"><span className="visually-hidden">Details</span></th></tr></thead>
            <tbody>{rows.slice(first, first + pageSize).map(item => <tr key={item.id}>
              <td>{item.label ?? 'Unclassified'}{!demo && !verified(item) && <span className="event-provenance">Unverified record</span>}<span className="mobile-event-time mono">{formatTime(item.timestamp)}</span></td><td className="mono desktop-cell">{formatTime(item.timestamp)}</td>
              <td className="mono desktop-cell">{verified(item) ? formatScore(item.score) : unavailable}</td>
              <td className="desktop-cell"><Status tone={item.severity ? severityTone[item.severity] : 'neutral'}>{item.severity ?? 'Unknown'}</Status></td>
              <td><span className="review-state">{item.acknowledged && <Check size={15} aria-hidden />}{labelReview(item)}</span></td>
              <td className="table-end"><Button variant="quiet" aria-label={'Review ' + (item.filename ?? item.label ?? 'event')}
                onClick={() => open(item)}>Review</Button></td>
            </tr>)}</tbody>
          </table></div>
          <div className="table-footer inline-between">
            <span className="mono">{first + 1}–{Math.min(first + pageSize, rows.length)} of {rows.length}</span>
            <div className="inline">
              <Button className="icon-button" aria-label="Previous page" disabled={current <= 1} onClick={() => setPage(current - 1)}><ChevronLeft size={17} aria-hidden /></Button>
              <Button className="icon-button" aria-label="Next page" disabled={current >= finalPage} onClick={() => setPage(current + 1)}><ChevronRight size={17} aria-hidden /></Button>
            </div>
          </div>
        </> : <Empty title={events.data?.length ? 'No matching events' : 'No events recorded'} icon={<FileText size={22} />}
          description={events.data?.length ? 'Try another search or filter.' : 'Events appear when the backend records a flagged prediction.'} />}
    </Panel>
    {selected && !confirm && <Modal title="Review event" dismiss={() => setSelected(null)} drawer>
      <div className="inline-between"><h3>{selected.label ?? 'Unclassified'}</h3>
        <Status tone={selected.acknowledged ? 'success' : 'neutral'}>{labelReview(selected)}</Status></div>
      <Details items={[
        { label: 'Clip', value: selected.filename ?? unavailable },
        { label: 'Recorded at', value: formatTime(selected.timestamp), mono: true },
        { label: 'Confidence', value: verified(selected) ? formatScore(selected.score) : unavailable, mono: true },
        { label: 'Severity', value: selected.severity ?? unavailable },
        { label: 'Evidence', value: demo ? 'Synthetic example' : verified(selected) ? 'Matched model analysis' : 'Unverified record' },
        { label: 'Acknowledged at', value: formatTime(selected.acknowledgedAt), mono: true },
      ]} />
      <p className="small">Acknowledgement records your review. Verify the clip and context before treating an event as evidence.</p>
      {action.error && <Message tone="danger">{action.error}</Message>}
      <div className="dialog-actions">
        <Button variant="danger" onClick={() => { action.clearError(); setConfirm(true); }}><Trash2 size={16} aria-hidden />Delete event</Button>
        <Button variant="primary" disabled={selected.acknowledged !== false || action.busy} onClick={() => markReviewed(selected)}>
          <Check size={16} aria-hidden />Acknowledge
        </Button>
      </div>
    </Modal>}
    {selected && confirm && <Confirm title="Delete event" action="Delete event" description="This removes the saved event from the Event Log."
      dismiss={() => setConfirm(false)} busy={action.busy} error={action.error} confirm={() => void action.run(async signal => {
        await api.removeEvent(selected.id, signal);
        if (!signal.aborted) { setConfirm(false); setSelected(null); events.reload(); }
      })} />}
  </div>;
}
