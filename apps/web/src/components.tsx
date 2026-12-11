import { useState, type FormEvent, type ReactNode, type SelectHTMLAttributes } from 'react';
import { Activity, AlertCircle, ArrowRight, Check, ChevronDown, Circle, CircleAlert, CircleCheck, Clock3, Copy, Database, GitBranch, LoaderCircle, Search, Workflow, Wrench, Zap } from 'lucide-react';
import { Link } from 'react-router-dom';
import { formatCost, formatDuration, showDate, statusLabel, type Trace } from './trace-model';

export function Mark({ small = false }: { small?: boolean }) {
  return <span className={'brand-mark' + (small ? ' small' : '')} aria-hidden="true"><Workflow size={small ? 15 : 20} strokeWidth={2.2} /></span>;
}

export function Select({ children, ...props }: SelectHTMLAttributes<HTMLSelectElement>) {
  return <span className="select"><select {...props}>{children}</select><ChevronDown size={13} aria-hidden="true" /></span>;
}

export function ErrorMessage({ message, retry }: { message?: string; retry?: () => void }) {
  if (!message) return null;
  return <div className="notice error" role="alert"><AlertCircle size={16} /><span>{message}</span>{retry && <button className="text-button" onClick={retry}>Retry</button>}</div>;
}

export const Loading = () => <div className="loading-state" role="status"><LoaderCircle size={17} className="rotate" /> Loading workspace data…</div>;

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return <div className="empty"><div className="empty-icon"><Activity size={19} /></div><h3>{title}</h3>{children && <div>{children}</div>}{action}</div>;
}

export function PageHeading({ title, description, actions, eyebrow }: { title: string; description: string; actions?: ReactNode; eyebrow?: ReactNode }) {
  return <div className="page-heading"><div>{eyebrow}<h1>{title}</h1><p>{description}</p></div>{actions && <div className="heading-actions">{actions}</div>}</div>;
}

export function SectionHeading({ title, description, actions }: { title: string; description?: string; actions?: ReactNode }) {
  return <div className="section-heading"><div><h2>{title}</h2>{description && <p>{description}</p>}</div>{actions && <div className="section-actions">{actions}</div>}</div>;
}

export function Status({ status }: { status: string }) {
  const Icon = status === 'ok' || status === 'completed' || status === 'supported' ? CircleCheck
    : status === 'error' || status === 'failed' || status === 'contradicted' ? CircleAlert
    : status === 'running' || status === 'queued' ? Clock3 : Circle;
  const style = ['completed', 'supported'].includes(status) ? 'ok' : ['failed', 'contradicted'].includes(status) ? 'error' : status;
  return <span className={'status ' + style}><Icon size={13} strokeWidth={1.9} aria-hidden="true" />{statusLabel[status] ?? status.replaceAll('_', ' ')}</span>;
}

export function KindIcon({ kind, size = 13 }: { kind: string; size?: number }) {
  const Icon = { agent: Workflow, llm: Zap, tool: Wrench, retrieval: Database, embedding: Database, custom: GitBranch, evaluation: CircleCheck }[kind] ?? Activity;
  return <span className={'kind-icon ' + kind}><Icon size={size} aria-hidden="true" /></span>;
}

export function TraceTable({ traces, full = false }: { traces: Trace[]; full?: boolean }) {
  if (!traces.length) return <Empty title="No traces in this view">Adjust the filters or send a trace to this project.</Empty>;
  return <div className="table-scroll"><table className="data-table trace-table">
    <thead><tr><th>Trace</th><th>Status</th><th className="trace-env">Environment</th><th className="right">Latency</th>{full && <th className="right trace-spans">Spans</th>}<th className="right">Cost</th><th className="trace-start">Started at <small>UTC</small></th><th className="trace-actions"><span className="sr-only">Open trace</span></th></tr></thead>
    <tbody>{traces.map(trace => <tr key={trace.id}>
      <td><Link className="trace-link" to={'/traces/' + encodeURIComponent(trace.id)}><KindIcon kind="agent" /><span><strong>{trace.name}</strong><code>{trace.id.slice(0, 12)}</code></span></Link></td>
      <td><Status status={trace.status} /></td><td className="trace-env"><span className={'environment ' + trace.environment}><i />{trace.environment}</span></td>
      <td className="mono right">{formatDuration(trace.duration_ms)}</td>{full && <td className="mono right trace-spans">{trace.span_count}</td>}<td className="mono right">{formatCost(trace.cost_usd, true)}</td>
      <td className="mono muted trace-start">{showDate(trace.start_time)}</td><td className="trace-actions"><Link className="row-arrow" aria-label={'Inspect ' + trace.name} to={'/traces/' + encodeURIComponent(trace.id)}><ArrowRight size={15} /></Link></td>
    </tr>)}</tbody>
  </table></div>;
}

export function SearchInput({ value, onChange, placeholder = 'Search traces' }: { value: string; onChange: (value: string) => void; placeholder?: string }) {
  return <label className="search-field"><Search size={16} aria-hidden="true" /><input type="search" aria-label={placeholder} placeholder={placeholder + '…'} value={value} onChange={event => onChange(event.target.value)} /></label>;
}

export function CopyButton({ value, label = 'Copy' }: { value: string; label?: string }) {
  const [state, setState] = useState('idle');
  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setState('copied');
    } catch {
      setState('error');
    }
  }
  return <button type="button" className="button" onClick={() => void copy()} aria-live="polite">{state === 'copied' ? <Check size={14} /> : <Copy size={14} />}{state === 'copied' ? 'Copied' : state === 'error' ? 'Copy unavailable' : label}</button>;
}

export function FormPanel({ title, children, submit, onSubmit, success = 'Saved.' }: { title: string; children: ReactNode; submit?: string; onSubmit: (data: FormData) => Promise<void>; success?: string }) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  async function handle(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!submit) return;
    const form = event.currentTarget;
    setError('');
    setMessage('');
    setBusy(true);
    try {
      await onSubmit(new FormData(form));
      setMessage(success);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'The request failed.');
    } finally {
      setBusy(false);
    }
  }
  return <form className="panel form-panel" onSubmit={event => void handle(event)}><h2>{title}</h2>{children}
    <ErrorMessage message={error} />{message && <p className="success-text" role="status">{message}</p>}
    {submit && <button type="submit" className="button primary" disabled={busy}>{busy ? 'Working…' : submit}</button>}
  </form>;
}

export function ValueBlock({ value }: { value: unknown }) {
  if (value == null || value === '') return <p className="muted">No value captured.</p>;
  return <pre className="code-block">{typeof value === 'string' ? value : JSON.stringify(value, null, 2)}</pre>;
}
