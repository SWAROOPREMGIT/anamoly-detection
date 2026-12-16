import { Suspense, lazy, useMemo, useState } from 'react';
import { Activity, ArrowRight, Clapperboard, Cpu, Flag, Gauge, Inbox, Layers3, Radio } from 'lucide-react';
import { Link } from 'react-router-dom';
import { usePreferences } from '../providers/Preferences';
import { useQuery } from '../hooks/useQuery';
import { activitySummary, dailyActivity, formatNumber, formatScore } from '../utils/formatters';
import { AnalysisTable } from '../components/AnalysisTable';
import { Button, Empty, Message, Metric, PageHeader, Panel, Skeleton, Status, TextLink } from '../components/ui';

const ActivityChart = lazy(() => import('../components/charts').then(module => ({ default: module.ActivityChart })));

export default function Dashboard() {
  const { api, demo, setDemo, status, health, evaluations } = usePreferences();
  const results = useQuery(api.results);
  const counts = useQuery(api.pendingEvents);
  const model = useQuery(api.model);
  const [days, setDays] = useState(14);
  const summary = useMemo(() => results.data ? activitySummary(results.data) : null, [results.data]);
  const activity = summary ? dailyActivity(summary.analyzed, days) : [];
  const ready = status.data?.modelLoaded === true;
  const validationEvidence = evaluations.find(value => value.kind === 'validation' && Object.keys(value.metrics).length > 0);
  const validation = !!validationEvidence;
  const backend = health.data ? 'Connected' : health.loading ? 'Checking' : 'Unavailable';
  return <div className="stack overview">
    <PageHeader title="Overview" description="Review video analyses, model readiness, and research results."
      action={<Link className="button button-primary" to="/detection"><Clapperboard size={17} aria-hidden />Analyze video</Link>} />
    <section className="metric-grid" aria-label="Overview metrics">
      <Metric icon={<Clapperboard size={15} />} label="Analyzed clips" value={formatNumber(summary?.analyzed.length)} detail="Completed with a loaded model" />
      <Metric icon={<Flag size={15} />} label="Flagged clips" value={formatNumber(summary?.flagged)} detail="Fight, fall, or intrusion" />
      <Metric icon={<Gauge size={15} />} label="Mean confidence" value={formatScore(summary?.confidence)} detail="Across completed results" />
      <Metric icon={<Inbox size={15} />} label="Review queue" value={formatNumber(counts.data)} detail="Unacknowledged events" />
    </section>
    <div className="overview-panels">
      <Panel title="Analysis activity" description="Completed and flagged clips by day."
        action={<label className="range-picker"><span className="visually-hidden">Activity date range</span>
          <select value={days} onChange={event => setDays(Number(event.target.value))}>
            <option value={7}>Last 7 days</option><option value={14}>Last 14 days</option><option value={30}>Last 30 days</option>
          </select></label>}>
        {results.error ? <div className="panel-content"><Empty title="Activity unavailable" description={results.error}
          icon={<Activity size={21} />} action={<Button onClick={() => results.reload()}>Retry</Button>} /></div>
          : results.loading && !results.data ? <Skeleton label="Loading activity" rows={5} />
          : activity.length ? <Suspense fallback={<Skeleton label="Rendering activity chart" />}>
            <ActivityChart data={activity} /></Suspense>
          : <Empty title="No activity in this range" icon={<Activity size={21} />}
            description="Completed model analyses will appear here." />}
      </Panel>
      <Panel title="System readiness" className="readiness-panel">
        <div className="panel-content">
          <div className="readiness-row"><Radio size={16} aria-hidden /><div><strong>Backend API</strong>
            <span>{health.data?.service ?? 'Flask service'}</span></div>
            <Status tone={health.data ? 'success' : 'neutral'}>{backend}</Status></div>
          <div className="readiness-row"><Cpu size={16} aria-hidden /><div><strong>{demo ? 'Fixture model' : 'Serving model'}</strong>
            <span>{model.data?.name ?? 'Checkpoint status'}</span></div>
            <Status tone={ready ? 'success' : 'neutral'}>{demo ? 'Example' : ready ? 'Loaded' : status.data?.modelLoaded === false ? 'Unloaded' : 'Unknown'}</Status></div>
          <div className="readiness-row"><Layers3 size={16} aria-hidden /><div><strong>Model evaluation</strong>
            <span>{validationEvidence
              ? `${validationEvidence.dataset} · ${validationEvidence.model} · ${validationEvidence.samples ?? 'measured'} clips`
              : 'Validation evidence'}</span></div>
            <Status tone={validation ? 'success' : 'neutral'}>{validation ? 'Completed' : 'Pending'}</Status></div>
        </div>
        <div className="panel-foot inline-between">
          <Link to="/models"><TextLink>Model Laboratory</TextLink></Link>
          {!demo && !health.data && !health.loading && <Button className="demo-link" variant="quiet" onClick={() => setDemo(true)}>
            Explore demo <ArrowRight size={15} aria-hidden />
          </Button>}
        </div>
      </Panel>
    </div>
    <Panel title="Recent analyses" description="Latest clips classified by a loaded model."
      action={<Link className="button button-quiet" to="/detection">View history<ArrowRight size={15} aria-hidden /></Link>}>
      {results.error ? <div className="panel-content"><Message tone="neutral">{results.error}</Message></div>
        : results.loading && !results.data ? <Skeleton label="Loading recent analyses" />
        : summary?.analyzed.length ? <AnalysisTable rows={summary.analyzed.slice(0, 5)} />
        : <Empty title="No completed analyses" description="Analyze an authorized clip when the backend model is ready." />}
    </Panel>
  </div>;
}
