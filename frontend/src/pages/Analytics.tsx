import { useMemo, useState } from 'react';
import { Activity, BarChart3, Gauge, Layers3 } from 'lucide-react';
import { Link } from 'react-router-dom';
import { usePreferences } from '../providers/Preferences';
import { useQuery } from '../hooks/useQuery';
import { ActivityChart, DistributionChart } from '../components/charts';
import { ResearchEvidence } from '../components/Evidence';
import { Button, Empty, Message, Metric, PageHeader, Panel, Skeleton, Tabs, TextLink } from '../components/ui';
import { activitySummary, dailyActivity, formatNumber, formatScore } from '../utils/formatters';
import { models } from '../research/models';

const tabs = [{ value: 'activity', label: 'Operational activity' }, { value: 'validation', label: 'Validation evidence' }] as const;

export default function Analytics() {
  const { api, demo, evaluations } = usePreferences();
  const results = useQuery(api.results);
  const [tab, setTab] = useState<'activity' | 'validation'>('activity');
  const [days, setDays] = useState(30);
  const summary = useMemo(() => results.data ? activitySummary(results.data) : null, [results.data]);
  const activity = summary ? dailyActivity(summary.analyzed, days) : [];
  const groups = new Map<string, number>();
  const histogram = Array.from({ length: 5 }, (_, index) => ({ label: index * 20 + '–' + (index + 1) * 20 + '%', count: 0 }));
  let scored = 0;
  for (const item of summary?.analyzed ?? []) {
    if (item.label) groups.set(item.label, (groups.get(item.label) ?? 0) + 1);
    if (item.score !== null) { histogram[Math.min(4, Math.floor(item.score * 5))].count += 1; scored += 1; }
  }
  const classes = [...groups].map(([label, count]) => ({ label, count })).sort((a, b) => b.count - a.count);
  const verified = evaluations.filter(item => item.kind === 'validation');

  return <div className="stack">
    <PageHeader title="Analytics" description="Inspect classified clips and measured evaluation results."
      action={<Button onClick={() => results.reload()}>Refresh activity</Button>} />
    <Tabs id="analytics" options={[...tabs]} selected={tab} select={setTab} label="Analytics views" />
    <section role="tabpanel" id="analytics-panel" aria-labelledby={'analytics-' + tab} tabIndex={0} className="stack">
      {tab === 'activity' ? <>
        <section className="metric-grid analytics-metrics" aria-label="Analysis statistics">
          <Metric icon={<BarChart3 size={15} />} label="Completed analyses" value={formatNumber(summary?.analyzed.length)} />
          <Metric icon={<Activity size={15} />} label="Flagged predictions" value={formatNumber(summary?.flagged)} />
          <Metric icon={<Gauge size={15} />} label="Mean confidence" value={formatScore(summary?.confidence)} />
          <Metric icon={<Layers3 size={15} />} label="Classifications" value={formatNumber(summary ? classes.length : null)} />
        </section>
        <Panel title="Analysis over time" description={demo ? 'Synthetic clip activity.' : 'Daily counts from completed analyses with a loaded model.'}
          action={<label className="range-picker"><span className="visually-hidden">Analytics date range</span>
            <select value={days} onChange={event => setDays(Number(event.target.value))}>
              <option value={7}>Last 7 days</option><option value={14}>Last 14 days</option><option value={30}>Last 30 days</option>
            </select></label>}>
          {results.error ? <div className="panel-content"><Message tone="danger" action={<Button onClick={() => results.reload()}>Retry</Button>}>{results.error}</Message></div>
            : results.loading && !results.data ? <Skeleton label="Loading analysis data" />
            : activity.length ? <ActivityChart data={activity} />
            : <Empty title="No completed analyses in this range" icon={<Activity size={22} />} />}
        </Panel>
        {summary && <div className="two-columns">
          <Panel title="Classification distribution">
            {classes.length ? <DistributionChart rows={classes} title="Clip count by classification" /> : <Empty title="No classifications yet" />}
          </Panel>
          <Panel title="Confidence distribution" description="Scores describe predictions. Validation metrics use labeled data.">
            {scored ? <DistributionChart rows={histogram} title="Clip count by confidence range" /> : <Empty title="No confidence scores yet" />}
          </Panel>
        </div>}
      </> : verified.length ? verified.map(evidence => <Panel key={`${evidence.model}|${evidence.dataset}|${evidence.protocol}`} title={`${models.find(model => model.value === evidence.model)?.label ?? 'Evaluation'} · ${evidence.dataset} · ${(evidence.protocol ?? '').split(' ')[0]}`}>
        <div className="panel-content"><ResearchEvidence evidence={evidence} /></div>
      </Panel>) : <Panel title="Validation evidence" action={<Link to="/models"><TextLink>Model Laboratory</TextLink></Link>}>
        <div className="panel-content"><ResearchEvidence /></div>
      </Panel>}
    </section>
  </div>;
}
