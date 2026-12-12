import { useState } from 'react';
import { Activity, ArrowDownRight, ArrowRight, CalendarDays, CircleDollarSign, Clock3, Code2, Layers3, ListFilter, Radio, RotateCw, Shield } from 'lucide-react';
import { Link } from 'react-router-dom';
import { projectPath, useApi } from './api';
import { Sparkline, TrafficChart } from './charts';
import { Empty, ErrorMessage, Loading, PageHeading, SectionHeading, Select, TraceTable } from './components';
import { formatCompact, formatCost, formatCount, formatDuration, formatPercent, type Breakdown, type Overview, type Project, type Trace } from './trace-model';

const palette = ['#4262eb', '#8397f5', '#9c7cd6', '#54a99b', '#de9b4b'];
const modelTitle = (name: string) => name === 'unknown' ? 'Unknown model' : name;
const deltaLabel = (now: number | null, before?: number | null) => {
  if (now == null || before == null || before === 0) return undefined;
  const delta = (now - before) / before;
  return (delta > 0 ? '+' : '') + formatPercent(delta);
};

export function RangeSelect({ days, change }: { days: number; change: (days: number) => void }) {
  return <label className="range-field"><CalendarDays size={15} aria-hidden="true" /><Select aria-label="Date range" value={days} onChange={event => change(Number(event.target.value))}>
    <option value={1}>Last 24 hours</option><option value={7}>Last 7 days</option><option value={30}>Last 30 days</option><option value={90}>Last 90 days</option>
  </Select></label>;
}

function ModelMix({ items, total }: { items: Breakdown[]; total: number }) {
  const ranked = [...items].sort((a, b) => b.requests - a.requests);
  const visible = ranked.slice(0, 4);
  const rest = ranked.slice(4).reduce((count, item) => count + item.requests, 0);
  const entries = rest > 0 ? [...visible, { name: 'Other', requests: rest }] : visible;
  const aggregate = entries.reduce((sum, item) => sum + item.requests, 0);
  return <section className="panel mix-panel">
    <SectionHeading title="Model distribution" description="Trace counts by observed model" />
    {entries.length ? <>
      <div className="mix-bar" aria-hidden="true">{entries.map((entry, index) => <span key={entry.name} style={{ background: palette[index], flexGrow: entry.requests }} />)}</div>
      <ul className="mix-list">{entries.map((entry, index) => <li key={entry.name}><span className="mix-name"><i style={{ background: palette[index] }} />{modelTitle(entry.name)}</span><strong className="mono">{formatCount(entry.requests)}</strong><span className="mono muted">{aggregate > 0 ? Math.round(entry.requests * 100 / aggregate) + '%' : '—'}</span></li>)}</ul>
      <Link className="mix-link" to="/cost">Explore usage <ArrowRight size={14} /></Link>
    </> : <Empty title="No model data">{total ? 'Trace records have no recorded model.' : 'Model usage appears after ingestion.'}</Empty>}
  </section>;
}

export function OverviewPage({ project, costOnly = false }: { project: Project; costOnly?: boolean }) {
  const [days, setDays] = useState(7);
  const [environment, setEnvironment] = useState('');
  const [model, setModel] = useState('');
  const [provider, setProvider] = useState('');
  const [status, setStatus] = useState('');
  const [mode, setMode] = useState<'volume' | 'latency'>('volume');
  const [costMode, setCostMode] = useState<'cost' | 'tokens'>('cost');
  const baseline = useApi<Overview>(projectPath(project.id, '/overview', { days }), 20_000);
  const filtered = useApi<Overview>(environment || model || provider || status ? projectPath(project.id, '/overview', { days, environment, model, provider, status }) : undefined, 20_000);
  const overview = environment || model || provider || status ? filtered : baseline;
  const costReport = useApi<{ daily: Breakdown[]; monthly: Breakdown[]; most_expensive: Trace[] }>(
    costOnly ? projectPath(project.id, '/cost', { days, environment, model, provider, status }) : undefined, 20_000);
  const [period, setPeriod] = useState<'daily' | 'monthly'>('daily');
  const data = overview.data;
  const metrics = data?.metrics;
  const prior = data?.previous_metrics;
  const series = data?.series ?? [];
  const telemetry = metrics ? [
    { title: 'Total traces', value: formatCount(metrics.requests), note: formatCount(metrics.successful) + ' successful', icon: Activity, data: series.map(item => item.requests), color: '#8b9ef7', change: deltaLabel(metrics.requests, prior?.requests) },
    { title: 'Error rate', value: formatPercent(metrics.error_rate), note: formatCount(metrics.failed) + ' failed traces', icon: Shield, data: series.map(item => item.failed), color: '#d9887e', change: deltaLabel(metrics.error_rate, prior?.error_rate) },
    { title: 'P95 latency', value: formatDuration(metrics.p95_latency_ms), note: 'Median ' + formatDuration(metrics.median_latency_ms), icon: Clock3, data: series.map(item => item.p95_latency_ms), color: '#8c9af0', change: deltaLabel(metrics.p95_latency_ms, prior?.p95_latency_ms) },
    { title: 'Estimated cost', value: formatCost(metrics.cost_usd), note: metrics.cost_usd == null ? 'No pricing data' : formatCompact(metrics.total_tokens) + ' tokens', icon: CircleDollarSign, data: series.map(item => item.cost_usd), color: '#70aeb2', change: deltaLabel(metrics.cost_usd, prior?.cost_usd) },
  ] : [];
  const costMetrics = metrics ? [
    { title: 'Estimated spend', value: formatCost(metrics.cost_usd), note: formatCount(metrics.fully_costed_traces ?? metrics.costed_traces) + ' fully priced traces', icon: CircleDollarSign, data: series.map(item => item.cost_usd), color: '#8b9ef7', change: deltaLabel(metrics.cost_usd, prior?.cost_usd) },
    { title: 'Total tokens', value: formatCompact(metrics.total_tokens), note: formatCount(metrics.total_tokens) + ' recorded tokens', icon: Layers3, data: series.map(item => item.tokens), color: '#8c9af0', change: deltaLabel(metrics.total_tokens, prior?.total_tokens) },
    { title: 'Input tokens', value: formatCompact(metrics.input_tokens), note: 'Recorded usage', icon: ArrowDownRight, data: [], color: '#8c9af0', change: deltaLabel(metrics.input_tokens, prior?.input_tokens) },
    { title: 'Output tokens', value: formatCompact(metrics.output_tokens), note: 'Recorded usage', icon: ArrowRight, data: [], color: '#70aeb2', change: deltaLabel(metrics.output_tokens, prior?.output_tokens) },
  ] : [];
  const range = costOnly ? costMode : mode;
  return <>
    <PageHeading title={costOnly ? 'Usage & cost' : 'Overview'} description={costOnly ? 'Track recorded token usage and estimated spend across model providers.' : 'Monitor trace activity, model performance, and costs across your project.'} actions={<>
      {project.is_demo && <span className="demo-pill"><i /> Synthetic demo</span>}
      <Link className="button primary" to="/guide"><Code2 size={16} /> Connect SDK</Link>
    </>} />
    {project.is_demo && !costOnly && <section className="demo-start" aria-label="Start exploring AgentTrace">
      <div><h2>Debug an agent run from request to response</h2><p>Explore synthetic support runs, see where a model call failed, and check answers against reference evidence.</p></div>
      <div className="demo-start-actions"><Link className="text-button" to="/about">Product tour</Link><Link className="button" to="/traces?status=error">Inspect failed runs <ArrowRight size={14} /></Link></div>
    </section>}
    <div className="filter-toolbar">
      <RangeSelect days={days} change={setDays} />
      <Select aria-label="Environment" value={environment} onChange={event => setEnvironment(event.target.value)}>
        <option value="">All environments</option>{project.environments.map(item => <option key={item}>{item}</option>)}
      </Select>
      <details className="filter-menu"><summary className="button"><ListFilter size={15} /> Filters{[model, provider, status].filter(Boolean).length > 0 && <span className="filter-count">{[model, provider, status].filter(Boolean).length}</span>}</summary>
        <div className="popover filter-popover">
          <label>Model<Select value={model} onChange={event => setModel(event.target.value)}><option value="">All models</option>{baseline.data?.models.map(item => <option key={item.name}>{item.name}</option>)}</Select></label>
          <label>Provider<Select value={provider} onChange={event => setProvider(event.target.value)}><option value="">All providers</option>{baseline.data?.providers.map(item => <option key={item.name}>{item.name}</option>)}</Select></label>
          <label>Status<Select value={status} onChange={event => setStatus(event.target.value)}><option value="">Any status</option><option value="ok">Success</option><option value="error">Error</option><option value="running">Running</option></Select></label>
          <button className="text-button" onClick={() => { setModel(''); setProvider(''); setStatus(''); }}>Clear filters</button>
        </div>
      </details>
      <div className="filter-spacer" />
      <span className="refresh-note"><Radio size={13} /> {project.is_demo ? 'Stored demo traces' : 'Refreshes every 20s'}</span>
      <button className="icon-button" aria-label="Refresh overview" onClick={() => { overview.reload(); baseline.reload(); }}><RotateCw size={15} /></button>
    </div>
    <ErrorMessage message={overview.error} retry={overview.reload} />
    {overview.loading && <div className="metrics-grid skeleton" role="status" aria-label="Loading metrics">{Array.from({ length: 4 }, (_, index) => <div className="kpi" key={index}><i /><i /><i /></div>)}</div>}
    {!data && !overview.loading && !overview.error && <Loading />}
    {metrics && data && <>
      <div className="metrics-grid">{(costOnly ? costMetrics : telemetry).map(item => <article className="kpi" key={item.title}>
        <div className="kpi-label"><span><item.icon size={15} strokeWidth={1.8} /></span>{item.title}</div>
        <strong className="kpi-value">{item.value}</strong><div className="kpi-note">{item.note}{item.change && <span className="kpi-change" aria-label={item.change + ' versus prior range'} title="Compared with the preceding period of equal duration">{item.change}</span>}</div>
        <Sparkline data={item.data} color={item.color} />
      </article>)}</div>
      <div className="analytical-grid">
        <section className="panel throughput">
          <SectionHeading title={costOnly ? 'Usage over time' : 'Trace activity'} description={costOnly ? 'Recorded usage and estimates in the selected range' : 'Request throughput and errors in the selected range'} actions={
            costOnly ? <div className="segments" aria-label="Cost chart view"><button aria-pressed={costMode === 'cost'} onClick={() => setCostMode('cost')}>Spend</button><button aria-pressed={costMode === 'tokens'} onClick={() => setCostMode('tokens')}>Tokens</button></div>
              : <div className="segments" aria-label="Trace chart view"><button aria-pressed={mode === 'volume'} onClick={() => setMode('volume')}>Volume</button><button aria-pressed={mode === 'latency'} onClick={() => setMode('latency')}>P95 latency</button></div>
          } />
          <TrafficChart series={series} mode={range} />
          <div className="chart-legend"><span><i />{range === 'volume' ? 'Traces' : range === 'latency' ? 'P95 latency' : range === 'cost' ? 'Estimated spend' : 'Tokens'}</span>{range === 'volume' && <span><i className="coral" /> Errors</span>}<span className="utc">UTC</span></div>
        </section>
        <ModelMix items={data.models} total={metrics.requests} />
      </div>
      {costOnly ? <><CostBreakdowns data={data} /><ErrorMessage message={costReport.error} retry={costReport.reload} />
        {costReport.data && <>
          <section className="panel top-gap"><SectionHeading title="Spending history" description="Estimated cost and token usage by calendar period (UTC)" actions={<div className="segments"><button aria-pressed={period === 'daily'} onClick={() => setPeriod('daily')}>Daily</button><button aria-pressed={period === 'monthly'} onClick={() => setPeriod('monthly')}>Monthly</button></div>} />
            {costReport.data[period].length ? <BreakdownTable items={[...costReport.data[period]].reverse()} label="Period" /> : <Empty title="No records for this period" />}
          </section>
          <section className="panel top-gap"><SectionHeading title="Highest-cost traces" description="Ordered by available cost estimates" /><TraceTable traces={costReport.data.most_expensive} /></section>
        </>}
      </> :
        <section className="panel recent-panel"><SectionHeading title="Recent traces" description="Latest runs in the selected range" actions={<Link className="button" to="/traces">View all traces <ArrowRight size={15} /></Link>} /><TraceTable traces={data.recent_traces.slice(0, 8)} /></section>}
      {!costOnly && <section className="overview-meta" aria-label="Additional project metrics"><span>Average latency <strong>{formatDuration(metrics.avg_latency_ms)}</strong></span><span>P99 latency <strong>{formatDuration(metrics.p99_latency_ms)}</strong></span><span>Input / output tokens <strong>{formatCompact(metrics.input_tokens)} / {formatCompact(metrics.output_tokens)}</strong></span><Link to="/security">Security signals <strong>{formatCount(metrics.security_signals)}</strong> <ArrowRight size={13} /></Link></section>}
      {!costOnly && Boolean(data.evaluation_series?.length) && <section className="panel top-gap"><SectionHeading title="Evaluation trend" description="Daily mean across recorded scores in this view" actions={<Link to="/evaluations" className="button">Open evaluations <ArrowRight size={14} /></Link>} /><TrafficChart mode="evaluation" series={(data.evaluation_series ?? []).map(item => ({
        time: item.time, requests: item.count, failed: 0, tokens: null, cost_usd: null, p95_latency_ms: null, evaluation_score: item.score,
      }))} /><div className="chart-legend"><span><i /> Mean score</span><span className="utc">UTC</span></div></section>}
    </>}
  </>;
}

function CostBreakdowns({ data }: { data: Overview }) {
  const tables = [['By model', data.models], ['By provider', data.providers], ['By environment', data.environment_breakdown ?? data.environments.filter((item): item is Breakdown => typeof item !== 'string')]] as const;
  return <div className="usage-grid">{tables.filter(([, items]) => items.length).map(([title, items]) => <section className="panel" key={title}>
    <SectionHeading title={title} /><BreakdownTable items={[...items].sort((a, b) => (b.cost_usd ?? 0) - (a.cost_usd ?? 0))} />
  </section>)}</div>;
}

function BreakdownTable({ items, label = 'Name' }: { items: Breakdown[]; label?: string }) {
  return <div className="table-scroll"><table className="data-table">
    <thead><tr><th>{label}</th><th className="right">Tokens</th><th className="right">Cost</th></tr></thead>
    <tbody>{items.map(item => <tr key={item.name}><td>{item.name}</td><td className="mono right">{formatCount(item.tokens)}</td><td className="mono right">{formatCost(item.cost_usd)}</td></tr>)}</tbody>
  </table></div>;
}
