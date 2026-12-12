import { useEffect, useMemo, useState } from 'react';
import { ArrowLeft, ArrowRight, ChevronDown, ChevronRight, CircleHelp, Clock3, GitBranch, Layers3, RotateCw, ScanLine } from 'lucide-react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { projectPath, useApi } from './api';
import { CopyButton, Empty, ErrorMessage, KindIcon, Loading, PageHeading, SearchInput, SectionHeading, Select, Status, TraceTable, ValueBlock } from './components';
import { RangeSelect } from './overview';
import type { Evaluation } from './quality';
import { formatCompact, formatCost, formatCount, formatDuration, formatPercent, showDate, spanTiming, spanTree, type Overview, type Page, type Project, type Trace, type TraceDetail } from './trace-model';

const PAGE_SIZE = 25;

export function TracesPage({ project }: { project: Project }) {
  const [params, setParams] = useSearchParams();
  const q = params.get('q') ?? '';
  const [query, setQuery] = useState(q);
  const [offset, setOffset] = useState(0);
  const days = Number(params.get('days') ?? '7');
  const environment = params.get('environment') ?? '';
  const status = params.get('status') ?? '';
  const provider = params.get('provider') ?? '';
  const model = params.get('model') ?? '';
  const session = params.get('session_id') ?? '';
  useEffect(() => setQuery(q), [q]);
  useEffect(() => {
    const timer = window.setTimeout(() => {
      if (query !== q) {
        setParams(previous => {
          const next = new URLSearchParams(previous);
          if (query.trim()) next.set('q', query.trim());
          else next.delete('q');
          return next;
        }, { replace: true });
        setOffset(0);
      }
    }, 200);
    return () => window.clearTimeout(timer);
  }, [q, query, setParams]);
  const setFilter = (name: string, value: string) => {
    setParams(previous => {
      const next = new URLSearchParams(previous);
      if (value) next.set(name, value);
      else next.delete(name);
      return next;
    }, { replace: true });
    setOffset(0);
  };
  const filters = useApi<Overview>(projectPath(project.id, '/overview', { days }));
  const traces = useApi<Page<Trace>>(projectPath(project.id, '/traces', { days, environment, status, model, provider, session_id: session, q, limit: PAGE_SIZE, offset }), 20_000);
  const data = traces.data;
  return <>
    <PageHeading title="Traces" description="Inspect individual runs and the execution steps behind them." actions={<button className="button" onClick={traces.reload}><RotateCw size={15} /> Refresh</button>} />
    <div className="filter-toolbar">
      <SearchInput value={query} onChange={setQuery} /><RangeSelect days={days} change={value => setFilter('days', String(value))} />
      <Select aria-label="Environment" value={environment} onChange={event => setFilter('environment', event.target.value)}><option value="">All environments</option>{project.environments.map(item => <option key={item}>{item}</option>)}</Select>
      <Select aria-label="Status" value={status} onChange={event => setFilter('status', event.target.value)}><option value="">Any status</option><option value="ok">Success</option><option value="error">Error</option><option value="running">Running</option></Select>
      <Select aria-label="Provider" value={provider} onChange={event => setFilter('provider', event.target.value)}><option value="">Any provider</option>{filters.data?.providers.map(item => <option key={item.name}>{item.name}</option>)}</Select>
      <Select aria-label="Model" value={model} onChange={event => setFilter('model', event.target.value)}><option value="">Any model</option>{filters.data?.models.map(item => <option key={item.name}>{item.name}</option>)}</Select>
      {session && <button className="button" onClick={() => setFilter('session_id', '')}>Clear session filter</button>}
    </div>
    <ErrorMessage message={traces.error} retry={traces.reload} />
    <section className="panel"><SectionHeading title="Trace explorer" description={data ? formatCount(data.total) + (data.total === 1 ? ' matching trace' : ' matching traces') : undefined} />
      {traces.loading && <Loading />}{data && <TraceTable traces={data.items} full />}
      {data && data.total > PAGE_SIZE && <div className="pager"><span>{offset + 1}–{Math.min(offset + data.items.length, data.total)} of {data.total}</span>
        <button className="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}><ArrowLeft size={14} /> Previous</button>
        <button className="button" disabled={offset + PAGE_SIZE >= data.total} onClick={() => setOffset(offset + PAGE_SIZE)}>Next <ArrowRight size={14} /></button>
      </div>}
    </section>
  </>;
}

export function DetailPage({ project }: { project: Project }) {
  const { id = '' } = useParams();
  const trace = useApi<TraceDetail>(projectPath(project.id, '/traces/' + encodeURIComponent(id)), 15_000);
  if (trace.loading) return <Loading />;
  return <>
    <Link className="back-link" to="/traces"><ArrowLeft size={15} /> All traces</Link>
    <ErrorMessage message={trace.error} retry={trace.reload} />
    {trace.data && <TraceExecution key={trace.data.id} detail={trace.data} project={project} />}
  </>;
}

function TraceExecution({ detail, project }: { detail: TraceDetail; project: Project }) {
  const [collapsed, setCollapsed] = useState(new Set<string>());
  const [activeSpan, setActiveSpan] = useState('');
  const [tab, setTab] = useState('payload');
  const [view, setView] = useState('waterfall');
  const evaluations = useApi<Evaluation[]>(projectPath(project.id, '/evaluations', { trace_id: detail.id }), 20_000);
  const rows = useMemo(() => spanTree(detail.spans, collapsed), [detail.spans, collapsed]);
  const first = rows[0]?.span;
  const selected = detail.spans.find(span => span.span_id === activeSpan) ?? first;
  const starts = detail.spans.map(span => Date.parse(span.start_time)).filter(Number.isFinite);
  const ends = detail.spans.map(span => Date.parse(span.end_time ?? span.start_time)).filter(Number.isFinite);
  const start = Math.min(Date.parse(detail.start_time), ...starts);
  const elapsed = Math.max(1, Math.max(Date.parse(detail.end_time ?? detail.start_time), ...ends) - start);
  const toggle = (id: string) => setCollapsed(previous => {
    const next = new Set(previous);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    return next;
  });
  return <>
    <PageHeading title={detail.name} description={showDate(detail.start_time) + ' UTC · ' + detail.environment} actions={<><Status status={detail.status} /><CopyButton value={detail.id} label="Copy trace ID" /></>} />
    <dl className="detail-summary panel">
      <div><dt>Trace ID</dt><dd className="mono" title={detail.id}>{detail.id}</dd></div>
      <div><dt>Latency</dt><dd>{formatDuration(detail.duration_ms)}</dd></div>
      <div><dt>Spans</dt><dd>{formatCount(detail.span_count)}</dd></div>
      <div><dt>Input / output tokens</dt><dd>{formatCount(detail.input_tokens)} / {formatCount(detail.output_tokens)}</dd></div>
      <div><dt>Estimated cost</dt><dd>{formatCost(detail.cost_usd, true)}</dd></div>
      {detail.session_id && <div><dt>Session</dt><dd><Link to={'/traces?session_id=' + encodeURIComponent(detail.session_id)}>{detail.session_id}</Link></dd></div>}
    </dl>
    {detail.tags?.length > 0 && <div className="tag-row">{detail.tags.map(tag => <span key={tag}>{tag}</span>)}</div>}
    <div className="execution-grid">
      <section className="panel waterfall-panel">
        <SectionHeading title="Execution" description="Select a span to inspect its evidence" actions={<div className="segments" aria-label="Trace visualization"><button aria-pressed={view === 'waterfall'} onClick={() => setView('waterfall')}><Clock3 size={14} /> Timeline</button><button aria-pressed={view === 'tree'} onClick={() => setView('tree')}><GitBranch size={14} /> Tree</button></div>} />
        {!rows.length && <Empty title="No spans recorded">Execution steps appear once received.</Empty>}
        {rows.length > 0 && <div className={'waterfall ' + (view === 'tree' ? 'tree-only' : '')} role="region" aria-label={view === 'waterfall' ? 'Trace timeline' : 'Trace span tree'}>
          <div className="waterfall-label"><span>Span name</span>{view === 'waterfall' && <div className="waterfall-ruler" aria-label="Elapsed time">{[0, 1, 2, 3, 4].map(mark => <span key={mark}>{formatDuration(elapsed * mark / 4)}</span>)}</div>}<span>Duration</span></div>
          {rows.map(({ span, depth, hasChildren }) => {
            const timing = spanTiming(span, start, elapsed);
            return <div className={'waterfall-row' + (selected?.span_id === span.span_id ? ' selected' : '')} key={span.span_id}>
              <div className="waterfall-name" style={{ paddingLeft: 10 + Math.min(depth, 8) * 13 }}>
                {hasChildren ? <button className="tree-toggle" type="button" aria-label={(collapsed.has(span.span_id) ? 'Expand ' : 'Collapse ') + span.name} aria-expanded={!collapsed.has(span.span_id)} onClick={() => toggle(span.span_id)}>{collapsed.has(span.span_id) ? <ChevronRight size={14} /> : <ChevronDown size={14} />}</button> : <span className="tree-toggle-gap" />}
                <button type="button" aria-pressed={selected?.span_id === span.span_id} className="span-select" title={span.name} onClick={() => setActiveSpan(span.span_id)}><KindIcon kind={span.kind} /><strong>{span.name}</strong></button>
              </div>
              {view === 'waterfall' && <div className="waterfall-track"><button className={'waterfall-bar ' + (span.status === 'error' ? 'failed' : span.kind)} style={{ left: timing.left + '%', width: timing.width + '%' }} type="button" tabIndex={-1} aria-label={'Inspect ' + span.name} onClick={() => setActiveSpan(span.span_id)} /></div>}
              <span className="span-duration mono">{formatDuration(span.duration_ms)}</span>
            </div>;
          })}
        </div>}
      </section>
      <section className="panel inspector-panel">
        <SectionHeading title="Span inspector" actions={<ScanLine size={17} aria-hidden="true" />} />
        {selected ? <>
          <div className="inspector-title"><KindIcon kind={selected.kind} size={16} /><div><h3>{selected.name}</h3><code>{selected.span_id.slice(0, 16)}</code></div><Status status={selected.status} /></div>
          <dl className="inspector-meta">
            <div><dt>Type</dt><dd>{selected.kind}</dd></div><div><dt>Latency</dt><dd>{formatDuration(selected.duration_ms)}</dd></div>
            <div><dt>Model</dt><dd>{selected.model ?? '—'}</dd></div><div><dt>Provider</dt><dd>{selected.provider ?? '—'}</dd></div>
            <div><dt>Tokens (in / out)</dt><dd>{formatCompact(selected.input_tokens)} / {formatCompact(selected.output_tokens)}</dd></div><div><dt>Cost</dt><dd>{formatCost(selected.cost_usd, true)}</dd></div>
          </dl>
          <div className="tabs" aria-label="Inspect span fields">{['payload', 'metadata', 'error'].map(item => <button key={item} onClick={() => setTab(item)} aria-pressed={tab === item}>{item === 'payload' ? 'Inputs & outputs' : item}</button>)}</div>
          <div className="inspector-content">{tab === 'payload' ? <><h4>Input</h4><ValueBlock value={selected.input} /><h4>Output</h4><ValueBlock value={selected.output} /></> : <ValueBlock value={tab === 'metadata' ? selected.metadata : selected.error} />}</div>
        </> : <Empty title="No span selected" />}
      </section>
    </div>
    <section className="panel debug-panel">
      <SectionHeading title="Debugging evidence" description="Observations and actions derived from this trace." actions={<CircleHelp size={17} />} />
      <div className="debug-columns"><div><h3>Observed</h3><Evidence items={detail.debug?.observations} /></div><div><h3>Suggested actions</h3><Evidence items={detail.debug?.actions} /></div></div>
      <Link className="text-button debug-link" to={'/evaluations?trace_id=' + encodeURIComponent(detail.id)}>Evaluate this trace <ArrowRight size={14} /></Link>
    </section>
    {Boolean(evaluations.data?.length) && <section className="panel top-gap"><SectionHeading title="Trace evaluations" />
      <div className="table-scroll"><table className="data-table"><thead><tr><th>Method</th><th>Status</th><th>Score</th><th>Explanation</th></tr></thead>
        <tbody>{evaluations.data?.map((item, index) => <tr key={item.id ?? index}><td>{item.metric.replaceAll('_', ' ')}</td><td><Status status={item.status} /></td><td className="mono">{formatPercent(item.score)}</td><td className="description-cell">{item.explanation}</td></tr>)}</tbody>
      </table></div>
    </section>}
  </>;
}

function Evidence({ items }: { items?: unknown[] }) {
  if (!items?.length) return <p className="muted">No evidence to display.</p>;
  return <ul className="evidence-list">{items.map((item, index) => {
    if (typeof item === 'string') return <li key={index}>{item}</li>;
    const data = item as { message?: string; summary?: string; detail?: string; evidence?: string; text?: string; action?: string; title?: string; span_id?: string } | null;
    const description = data?.message ?? data?.summary ?? data?.text ?? data?.action ?? data?.detail ?? data?.title;
    return <li key={index}>{description || <ValueBlock value={item} />}{data?.evidence && <small>{data.evidence}</small>}{data?.span_id && <code>{data.span_id.slice(0, 12)}</code>}</li>;
  })}</ul>;
}

interface Session { id: string; traces: number; failed: number; started_at: string; last_seen_at: string; cost_usd: number | null }
export function SessionsPage({ project }: { project: Project }) {
  const [days, setDays] = useState(7);
  const [offset, setOffset] = useState(0);
  const sessions = useApi<{ items: Session[]; total: number }>(projectPath(project.id, '/sessions', { days, offset, limit: PAGE_SIZE }), 20_000);
  return <><PageHeading title="Sessions" description="Follow related executions grouped by the session identifier you send." actions={<RangeSelect days={days} change={value => { setDays(value); setOffset(0); }} />} />
    <ErrorMessage message={sessions.error} retry={sessions.reload} />
    <section className="panel"><SectionHeading title="Session history" description={sessions.data ? formatCount(sessions.data.total) + ' sessions' : undefined} />
      {sessions.loading && <Loading />}{sessions.data?.items.length ? <div className="table-scroll"><table className="data-table">
        <thead><tr><th>Session</th><th className="right">Traces</th><th className="right">Errors</th><th className="right">Cost</th><th>Last seen <small>UTC</small></th></tr></thead>
        <tbody>{sessions.data.items.map(item => <tr key={item.id}><td><Link className="trace-link" to={'/traces?days=' + days + '&session_id=' + encodeURIComponent(item.id)}><KindIcon kind="agent" />{item.id}</Link></td><td className="mono right">{formatCount(item.traces)}</td><td className="mono right">{formatCount(item.failed)}</td><td className="mono right">{formatCost(item.cost_usd)}</td><td className="mono muted">{showDate(item.last_seen_at)}</td></tr>)}</tbody>
      </table></div> : sessions.data && <Empty title="No sessions in this range"><Layers3 size={14} /> Send a session_id on a trace to group related runs.</Empty>}
      {sessions.data && sessions.data.total > PAGE_SIZE && <div className="pager">
        <span>{offset + 1}–{Math.min(offset + sessions.data.items.length, sessions.data.total)} of {sessions.data.total}</span>
        <button className="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}><ArrowLeft size={14} /> Previous</button>
        <button className="button" disabled={offset + PAGE_SIZE >= sessions.data.total} onClick={() => setOffset(offset + PAGE_SIZE)}>Next <ArrowRight size={14} /></button>
      </div>}
    </section></>;
}
