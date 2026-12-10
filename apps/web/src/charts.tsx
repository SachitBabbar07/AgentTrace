import { useEffect, useRef, useState } from 'react';
import { formatCompact, formatCost, formatCount, formatDuration, formatPercent, showDate, type Timeslice } from './trace-model';

type ChartMode = 'volume' | 'latency' | 'cost' | 'tokens' | 'evaluation';
type Point = { x: number; y: number; secondary?: number; available: boolean };

const value = (slice: Timeslice, mode: ChartMode) => ({
  volume: slice.requests,
  latency: slice.p95_latency_ms,
  cost: slice.cost_usd,
  tokens: slice.tokens,
  evaluation: slice.evaluation_score ?? null,
})[mode];
const hourLabel = new Intl.DateTimeFormat('en-GB', { timeZone: 'UTC', hour: '2-digit', minute: '2-digit' });

function axis(value: number | null, mode: ChartMode) {
  if (mode === 'latency') return formatDuration(value);
  if (mode === 'cost') return formatCost(value);
  if (mode === 'evaluation') return formatPercent(value);
  return formatCompact(value);
}

function scale(max: number) {
  if (!max) return 4;
  const base = 10 ** Math.floor(Math.log10(max / 4));
  const step = [1, 2, 2.5, 5, 10].find(candidate => candidate * base >= max / 4) ?? 10;
  return step * base * 4;
}

export function TrafficChart({ series, mode = 'volume' }: { series: Timeslice[]; mode?: ChartMode }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const coordinates = useRef<Point[]>([]);
  const [hover, setHover] = useState<number | null>(null);
  const maximum = mode === 'evaluation' ? 1 : scale(Math.max(0, ...series.map(slice => value(slice, mode) ?? 0)));
  const hourly = series.length > 1 && Date.parse(series[1].time) - Date.parse(series[0].time) <= 3_600_000;
  useEffect(() => {
    const node = canvas.current;
    const context = node?.getContext('2d');
    if (!node || !context) return;
    const draw = () => {
      const width = node.clientWidth;
      const height = node.clientHeight;
      const ratio = window.devicePixelRatio || 1;
      node.width = width * ratio;
      node.height = height * ratio;
      context.scale(ratio, ratio);
      const left = 51;
      const right = Math.max(left + 5, width - 12);
      const top = 12;
      const bottom = height - 28;
      const step = (right - left) / Math.max(1, series.length);
      context.font = '10px "IBM Plex Mono", monospace';
      context.textBaseline = 'middle';
      context.textAlign = 'right';
      for (let index = 0; index <= 4; index += 1) {
        const y = top + (bottom - top) * index / 4;
        context.strokeStyle = index === 4 ? '#dfe4ed' : '#eaedf3';
        context.setLineDash(index === 4 ? [] : [3, 3]);
        context.beginPath();
        context.moveTo(left, y + 0.5);
        context.lineTo(right, y + 0.5);
        context.stroke();
        context.fillStyle = '#68758b';
        context.fillText(axis(maximum * (4 - index) / 4, mode), left - 10, y);
      }
      context.setLineDash([]);
      coordinates.current = series.map((slice, index) => {
        const amount = value(slice, mode);
        return { x: left + step * (index + 0.5), y: bottom - (amount ?? 0) / maximum * (bottom - top),
          secondary: mode === 'volume' ? bottom - slice.failed / maximum * (bottom - top) : undefined, available: amount !== null };
      });
      const pixels = Math.max(2, Math.min(32, step * 0.55));
      for (const [index, point] of coordinates.current.entries()) {
        if (!point.available) continue;
        const height = bottom - point.y;
        if (height > 0) {
          context.fillStyle = index === hover ? '#2949e5' : '#a9b7ff';
          context.beginPath();
          context.roundRect(point.x - pixels / 2, point.y, pixels, height, [3, 3, 0, 0]);
          context.fill();
        }
        if (point.secondary !== undefined && point.secondary < bottom) {
          context.fillStyle = '#e87665';
          context.fillRect(point.x - pixels / 2, point.secondary, pixels, bottom - point.secondary);
        }
      }
      const labelStep = Math.max(1, Math.ceil(series.length / Math.max(2, Math.floor(width / 90))));
      context.textAlign = 'center';
      context.fillStyle = '#68758b';
      for (let index = 0; index < series.length; index += labelStep) {
        const time = series[index].time;
        const label = hourly ? hourLabel.format(new Date(time)) : showDate(time, true);
        context.fillText(label, coordinates.current[index].x, height - 10);
      }
    };
    const observer = new ResizeObserver(draw);
    observer.observe(node);
    draw();
    return () => observer.disconnect();
  }, [series, mode, maximum, hover, hourly]);
  const active = hover === null ? undefined : series[hover];
  const spot = hover === null ? undefined : coordinates.current[hover];
  const hasValues = series.some(slice => value(slice, mode) !== null);
  if (!hasValues) return <div className="chart-empty">No measurements in this range.</div>;
  return <div className="chart-wrap">
    <canvas ref={canvas} aria-label={mode === 'volume' ? 'Trace throughput over time' : mode + ' over time'} role="img"
      onPointerMove={event => {
        const x = event.clientX - event.currentTarget.getBoundingClientRect().left;
        let closest = 0;
        coordinates.current.forEach((point, index) => {
          if (Math.abs(point.x - x) < Math.abs((coordinates.current[closest]?.x ?? 0) - x)) closest = index;
        });
        setHover(closest);
      }} onPointerLeave={() => setHover(null)} />
    {active && spot && <div className="chart-tooltip" style={{ left: Math.max(65, Math.min((canvas.current?.clientWidth ?? spot.x + 64) - 64, spot.x)) }} aria-hidden="true"><strong>{showDate(active.time, !hourly)}</strong><span>{axis(value(active, mode), mode)} {mode === 'volume' ? 'traces' : ''}</span>{mode === 'volume' && <span>{formatCount(active.failed)} errors</span>}</div>}
    <details className="chart-data"><summary>View chart data</summary><div className="chart-data-list">{series.map(slice => <div key={slice.time}><span>{showDate(slice.time)}</span><span>{axis(value(slice, mode), mode)}{mode === 'volume' && ' · ' + formatCount(slice.failed) + ' errors'}</span></div>)}</div></details>
  </div>;
}

export function Sparkline({ data, color }: { data: (number | null)[]; color: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const context = ref.current?.getContext('2d');
    if (!context || data.length < 2 || data.every(item => item == null)) return;
    const max = Math.max(...data.map(item => item ?? 0), 0.00001);
    context.clearRect(0, 0, 112, 58);
    context.beginPath();
    let started = false;
    data.forEach((item, index) => {
      if (item == null) { started = false; return; }
      const x = 2 + index / (data.length - 1) * 108;
      const y = 52 - item / max * 38;
      if (started) context.lineTo(x, y);
      else context.moveTo(x, y);
      started = true;
    });
    context.strokeStyle = color;
    context.lineWidth = 2.6;
    context.lineCap = 'round';
    context.lineJoin = 'round';
    context.stroke();
  }, [data, color]);
  return <canvas className="sparkline" width="112" height="58" ref={ref} aria-hidden="true" />;
}
