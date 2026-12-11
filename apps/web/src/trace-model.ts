export type TraceStatus = 'ok' | 'error' | 'running';
export type SpanKind = 'agent' | 'llm' | 'tool' | 'retrieval' | 'embedding' | 'custom' | 'evaluation';

export interface Trace {
  id: string;
  name: string;
  environment: string;
  status: TraceStatus;
  start_time: string;
  end_time?: string | null;
  duration_ms?: number | null;
  span_count: number;
  model?: string | null;
  provider?: string | null;
  input_tokens?: number | null;
  output_tokens?: number | null;
  cost_usd?: number | null;
  session_id?: string | null;
  tags: string[];
}

export interface Span {
  span_id: string;
  trace_id: string;
  parent_span_id?: string | null;
  name: string;
  kind: SpanKind;
  start_time: string;
  end_time?: string | null;
  status: TraceStatus;
  duration_ms?: number | null;
  input?: unknown;
  output?: unknown;
  metadata?: unknown;
  error?: unknown;
  model?: string | null;
  provider?: string | null;
  input_tokens?: number | null;
  output_tokens?: number | null;
  cost_usd?: number | null;
}

export interface TraceDetail extends Trace {
  spans: Span[];
  debug: { observations: unknown[]; actions: unknown[] };
}

export interface Project {
  id: string;
  name: string;
  workspace_id: string;
  environments: string[];
  is_demo: boolean;
  role?: string;
}

export function canManageProject(project: Project) {
  return project.role === 'owner' || project.role === 'admin';
}

export function canWriteProject(project: Project) {
  return canManageProject(project) || project.role === 'developer';
}

export interface Workspace { id: string; name: string; role: string }
export interface User { id: string; name: string; email: string }
export interface Breakdown { name: string; requests: number; cost_usd: number | null; tokens: number | null }
export interface Timeslice {
  time: string;
  requests: number;
  failed: number;
  cost_usd: number | null;
  tokens: number | null;
  p95_latency_ms: number | null;
  evaluation_score?: number;
}
export interface Metrics {
  requests: number;
  successful: number;
  failed: number;
  error_rate: number | null;
  avg_latency_ms: number | null;
  median_latency_ms: number | null;
  p95_latency_ms: number | null;
  p99_latency_ms: number | null;
  input_tokens: number | null;
  output_tokens: number | null;
  total_tokens: number | null;
  cost_usd: number | null;
  costed_traces: number;
  fully_costed_traces?: number;
  active_projects: number;
  security_signals: number;
}
export interface Overview {
  metrics: Metrics;
  previous_metrics?: Metrics;
  series: Timeslice[];
  models: Breakdown[];
  providers: Breakdown[];
  environments: Breakdown[] | string[];
  environment_breakdown?: Breakdown[];
  evaluation_series?: { time: string; score: number; count: number }[];
  recent_traces: Trace[];
}
export interface Page<T> { items: T[]; total: number; limit: number; offset: number }
export type Query = Record<string, string | number | boolean | null | undefined>;
type SpanIdentity = { span_id: string; parent_span_id?: string | null; start_time: string; end_time?: string | null };

export function filterQuery(parameters: Query) {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(parameters)) {
    if (value !== null && value !== undefined && value !== '') search.set(key, String(value));
  }
  return search.size ? '?' + search.toString() : '';
}

export function spanTree<T extends SpanIdentity>(spans: T[], collapsed = new Set<string>()) {
  const ordered = [...spans].sort((a, b) => Date.parse(a.start_time) - Date.parse(b.start_time));
  const ids = new Set(ordered.map(span => span.span_id));
  const children = new Map<string, T[]>();
  const roots: T[] = [];
  for (const span of ordered) {
    const parent = span.parent_span_id;
    if (parent && parent !== span.span_id && ids.has(parent)) {
      const members = children.get(parent) ?? [];
      members.push(span);
      children.set(parent, members);
    } else {
      roots.push(span);
    }
  }
  const seen = new Set<string>();
  const rows: { span: T; depth: number; hasChildren: boolean }[] = [];
  const traverse = (seed: T) => {
    const stack = [{ span: seed, depth: 0, hidden: false }];
    while (stack.length) {
      const current = stack.pop()!;
      const { span, depth, hidden } = current;
      if (seen.has(span.span_id)) continue;
      seen.add(span.span_id);
      const members = children.get(span.span_id) ?? [];
      if (!hidden) rows.push({ span, depth, hasChildren: members.length > 0 });
      for (let index = members.length - 1; index >= 0; index -= 1) {
        stack.push({ span: members[index], depth: depth + 1, hidden: hidden || collapsed.has(span.span_id) });
      }
    }
  };
  roots.forEach(traverse);
  ordered.forEach(traverse);
  return rows;
}

export function spanTiming(span: SpanIdentity, start: number, range: number) {
  const from = Date.parse(span.start_time);
  const to = span.end_time ? Date.parse(span.end_time) : from;
  if (!Number.isFinite(from) || !Number.isFinite(to) || !Number.isFinite(start) || range <= 0) {
    return { left: 0, width: 0 };
  }
  const position = (value: number) => Math.max(0, Math.min(100, (value - start) / range * 100));
  const left = position(from);
  return { left, width: Math.max(0, position(to) - left) };
}

const counts = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 });
const compact = new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 });
const money = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });
export const formatCount = (value?: number | null) => value == null ? '—' : counts.format(value);
export const formatCompact = (value?: number | null) => value == null ? '—' : compact.format(value);
export const formatCost = (value?: number | null, precise = false) => {
  if (value == null) return '—';
  if (value > 0 && value < 0.000001) return '<$0.000001';
  if (value > 0 && (precise || value < 0.01)) return '$' + value.toFixed(value < 0.0001 ? 6 : 4);
  return money.format(value);
};
export const formatDuration = (value?: number | null) => {
  if (value == null) return '—';
  return value < 1000 ? Math.round(value) + ' ms' : (value / 1000).toFixed(2) + ' s';
};
export const formatPercent = (value?: number | null) => value == null ? '—' : (100 * value).toFixed(1) + '%';
export const showDate = (value: string, dateOnly = false) => {
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return value;
  const day = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' }).format(date);
  if (dateOnly) return day;
  return day + ', ' + new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', second: '2-digit', timeZone: 'UTC' }).format(date);
};
export const statusLabel: Record<string, string> = { ok: 'Success', error: 'Error', running: 'Running' };
