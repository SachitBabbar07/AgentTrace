import { useState } from 'react';
import { ArrowRight, Bell, Shield } from 'lucide-react';
import { Link } from 'react-router-dom';
import { projectPath, useApi, write } from './api';
import { Empty, ErrorMessage, FormPanel, Loading, PageHeading, SectionHeading, Select } from './components';
import { get, ProjectNotice } from './quality';
import { canWriteProject, formatCost, formatCount, formatDuration, formatPercent, showDate, type Project } from './trace-model';

interface Signal { id: string; trace_id: string; span_id: string; severity: string; category: string; description: string; created_at: string }
interface Rule { id: string; name: string; metric: string; threshold: number; severity: string; cooldown_minutes: number }
interface Alert extends Rule { value: number; created_at: string; acknowledged_at?: string | null }
const display = (key: string) => key.replaceAll('_', ' ');

function Severity({ value }: { value: string }) { return <span className={'severity ' + value}><i />{value}</span>; }

export function SecurityPage({ project }: { project: Project }) {
  const security = useApi<Signal[]>(projectPath(project.id, '/security'), 20_000);
  const [severity, setSeverity] = useState('');
  const visible = security.data?.filter(item => !severity || item.severity === severity);
  return <><PageHeading title="Security" description="Review risk signals found in captured trace data." actions={<span className="demo-pill"><Shield size={14} /> Risk signals</span>} />
    <div className="notice"><Shield size={16} /><span>Heuristic signals need human review and may miss or misclassify unsafe content.</span></div>
    <section className="panel"><SectionHeading title="Recent signals" description="Signals for the last seven days" actions={<Select aria-label="Signal severity" value={severity} onChange={event => setSeverity(event.target.value)}><option value="">All severities</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option></Select>} />
      <ErrorMessage message={security.error} retry={security.reload} />{security.loading && <Loading />}
      {visible?.length ? <div className="table-scroll"><table className="data-table"><thead><tr><th>Signal</th><th>Severity</th><th>Detected <small>UTC</small></th><th>Trace</th></tr></thead><tbody>{visible.map(item => <tr key={item.id}>
        <td className="description-cell"><strong>{display(item.category)}</strong><small>{item.description}</small></td><td><Severity value={item.severity} /></td><td className="mono">{showDate(item.created_at)}</td><td><Link className="text-button" to={'/traces/' + encodeURIComponent(item.trace_id)}>{item.trace_id.slice(0, 10)} <ArrowRight size={14} /></Link></td>
      </tr>)}</tbody></table></div> : visible && <Empty title="No signals in this view" />}
    </section>
  </>;
}

const choices = [['error_rate', 'Error rate'], ['avg_latency_ms', 'Average latency (ms)'], ['total_tokens', 'Token usage'], ['cost_usd', 'Estimated cost (USD)'], ['security_signals', 'Security signals'], ['evaluation_score', 'Evaluation score']];
const label = (metric: string) => choices.find(([id]) => id === metric)?.[1] ?? display(metric);
const amount = (value: number, metric: string) => metric === 'cost_usd' ? formatCost(value, true)
  : ['error_rate', 'evaluation_score'].includes(metric) ? formatPercent(value) : metric === 'avg_latency_ms' ? formatDuration(value) : formatCount(value);

export function AlertsPage({ project }: { project: Project }) {
  const canWrite = canWriteProject(project);
  const path = projectPath(project.id, '/alerts');
  const history = useApi<Alert[]>(path, 15_000);
  const rules = useApi<Rule[]>(path + '/rules');
  const [selected, setSelected] = useState<Rule>();
  const [metric, setMetric] = useState('error_rate');
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const refresh = () => { history.reload(); rules.reload(); };
  async function check() {
    setBusy(true);
    setError('');
    try {
      const result = await write<{ created: number }>(path + '/check');
      setMessage(result.created ? formatCount(result.created) + ' new alerts.' : 'No new alerts matched the active rules.');
      refresh();
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not check rules.'); }
    finally { setBusy(false); }
  }
  return <><PageHeading title="Alerts" description="Monitor thresholds over the trailing hour and acknowledge triggered alerts." actions={canWrite && <button className="button primary" disabled={busy} onClick={() => void check()}><Bell size={15} /> {busy ? 'Checking…' : 'Check rules now'}</button>} />
    {project.is_demo && <ProjectNotice />}
    <ErrorMessage message={history.error || rules.error || error} retry={refresh} />
    {message && <div className="notice" role="status">{message}</div>}
    <div className={canWrite ? 'settings-grid' : 'stack'}>
      <div className="stack">
        <section className="panel"><SectionHeading title="Alert history" />{history.loading && <Loading />}
          {history.data?.length ? <div className="table-scroll" tabIndex={0} role="region" aria-label="Alert history table"><table className="data-table"><thead><tr><th>Alert</th><th>Severity</th><th className="right">Value</th><th>Detected</th><th>State</th></tr></thead><tbody>{history.data.map(item => <tr key={item.id}>
            <td className="description-cell"><strong>{item.name}</strong><small>{label(item.metric)}</small></td><td><Severity value={item.severity} /></td><td className="right mono">{amount(item.value, item.metric)}</td><td>{showDate(item.created_at)}</td><td>{item.acknowledged_at ? 'Acknowledged' : !canWrite ? 'Open' : <button className="text-button" onClick={() => {
              setError('');
              void write(path + '/' + encodeURIComponent(item.id) + '/acknowledge').then(history.reload).catch(cause => setError(cause instanceof Error ? cause.message : 'Acknowledgment failed.'));
            }}>Acknowledge</button>}</td>
          </tr>)}</tbody></table></div> : history.data && <Empty title="No alert events" />}
        </section>
        <section className="panel"><SectionHeading title="Threshold rules" />{rules.loading && <Loading />}
          {rules.data?.length ? <div className="table-scroll" tabIndex={0} role="region" aria-label="Threshold rules table"><table className="data-table"><thead><tr><th>Rule</th><th>Metric</th><th className="right">Threshold</th><th>Cooldown</th></tr></thead><tbody>{rules.data.map(rule => <tr key={rule.id}>
            <td>{!canWrite ? rule.name : <button className="text-button" onClick={() => { setSelected(rule); setMetric(rule.metric); }}>{rule.name} <ArrowRight size={14} /></button>}</td><td>{label(rule.metric)}</td><td className="right mono">{amount(rule.threshold, rule.metric)}</td><td>{rule.cooldown_minutes} min</td>
          </tr>)}</tbody></table></div> : rules.data && <Empty title="No alert rules" />}
        </section>
      </div>
      {canWrite && <FormPanel key={selected?.id ?? 'new'} title={selected ? 'Edit rule' : 'New threshold'} submit={selected ? 'Update rule' : 'Create rule'} onSubmit={async form => {
        await write(path + '/rules' + (selected ? '/' + encodeURIComponent(selected.id) : ''), {
          name: get(form, 'name'), metric, threshold: Number(form.get('threshold')), severity: get(form, 'severity'),
          cooldown_minutes: Number(form.get('cooldown')),
        }, selected ? 'PUT' : 'POST');
        refresh();
      }}>
        {selected && <button type="button" className="text-button" onClick={() => { setSelected(undefined); setMetric('error_rate'); }}>Create a different rule</button>}
        <label>Name<input name="name" defaultValue={selected?.name} required /></label>
        <label>Metric<Select value={metric} onChange={event => setMetric(event.target.value)}>{choices.map(([id, title]) => <option key={id} value={id}>{title}</option>)}</Select></label>
        <label>Threshold<input name="threshold" type="number" min="0" max={['error_rate', 'evaluation_score'].includes(metric) ? 1 : 1e15} step="any" defaultValue={selected?.threshold} required /><small>{['error_rate', 'evaluation_score'].includes(metric) ? 'Enter a fraction between 0 and 1.' : 'Use the units in the metric name.'}</small></label>
        <label>Cooldown in minutes<input name="cooldown" type="number" min="1" max="10080" defaultValue={selected?.cooldown_minutes ?? 60} required /></label>
        <label>Severity<Select name="severity" defaultValue={selected?.severity ?? 'medium'}><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option></Select></label>
      </FormPanel>}
    </div>
  </>;
}
