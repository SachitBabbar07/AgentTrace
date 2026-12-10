import assert from 'node:assert/strict';
import test from 'node:test';
import { spanTree, spanTiming, formatCount, formatCost, filterQuery } from '../src/trace-model.ts';

const root = { span_id: 'root', name: 'run', start_time: '2026-12-10T08:00:00Z', end_time: '2026-12-10T08:00:02Z' };
const child = { span_id: 'child', parent_span_id: 'root', start_time: '2026-12-10T08:00:00.500Z', end_time: '2026-12-10T08:00:01Z' };

test('a child received before its parent nests under the right span', () => {
  const rows = spanTree([child, root]);
  assert.deepEqual(rows.map(({ span, depth }) => [span.span_id, depth]), [['root', 0], ['child', 1]]);
});

test('missing parents and cycles remain visible without recursion loops', () => {
  const rows = spanTree([{ ...root, parent_span_id: 'child' }, child, { ...root, span_id: 'orphan', parent_span_id: 'missing' }]);
  assert.deepEqual(rows.map(({ span }) => span.span_id).sort(), ['child', 'orphan', 'root']);
});

test('collapsing a parent hides its descendants', () => {
  assert.deepEqual(spanTree([root, child], new Set(['root'])).map(({ span }) => span.span_id), ['root']);
});

test('an overlapping span uses its absolute start and duration', () => {
  assert.deepEqual(spanTiming(child, Date.parse(root.start_time), 2_000), { left: 25, width: 25 });
});

test('a partial or skewed span stays inside the viewport', () => {
  const skewed = { ...child, start_time: '2026-12-10T07:59:59Z', end_time: null };
  const { left, width } = spanTiming(skewed, Date.parse(root.start_time), 2_000);
  assert.equal(left, 0);
  assert.equal(width, 0);
});

test('unknown telemetry and a measured zero have distinct representations', () => {
  assert.equal(formatCount(null), '—');
  assert.equal(formatCount(0), '0');
  assert.equal(formatCost(null), '—');
  assert.equal(formatCost(0), '$0.00');
});

test('trace search encodes the filter and omits empty values', () => {
  assert.equal(filterQuery({ days: 7, environment: '', q: 'a/b? c', status: 'error' }), '?days=7&q=a%2Fb%3F+c&status=error');
});
