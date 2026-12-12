import { useEffect, useRef, useState } from 'react';
import { ArrowRight, Download, FlaskConical, Play, RefreshCw } from 'lucide-react';
import { Link, useSearchParams } from 'react-router-dom';
import { projectPath, stream, useApi, write } from './api';
import { Empty, ErrorMessage, FormPanel, Loading, PageHeading, SectionHeading, Select, Status, ValueBlock } from './components';
import { canWriteProject, formatCost, formatCount, formatDuration, formatPercent, showDate, type Project } from './trace-model';

const metrics = [
  ['groundedness', 'Groundedness'],
  ['exact_match', 'Exact match'],
  ['similarity', 'Lexical similarity'],
  ['contains', 'Contains text'],
  ['json_schema', 'JSON schema'],
  ['human', 'Human feedback'],
  ['judge', 'Model judge'],
];
const metricTitle = (value: string) => metrics.find(([id]) => id === value)?.[1] ?? value;
const demoGroundedness = {
  output: 'Refunds are issued to the original payment method. Standard returns are accepted for 45 days. Gifts are eligible for store credit.',
  context: 'Refunds are issued to the original payment method.\nStandard returns are accepted for 30 days.',
};
export const get = (form: FormData, field: string) => String(form.get(field) ?? '');
export const lines = (value: string) => value.split('\n').map(line => line.trim()).filter(Boolean);
export interface Dataset { id: string; name: string; version: number; item_count: number; description?: string; created_at: string }
export interface Prompt { id: string; name: string; description?: string; created_at: string; version?: number }
export interface Evaluation {
  id?: string;
  trace_id?: string | null;
  metric: string;
  score: number | null;
  status: string;
  explanation: string;
  claims?: { claim: string; status: string; evidence?: unknown }[];
  version?: string;
  created_at?: string;
  model?: string | null;
}
interface Experiment {
  id: string;
  name: string;
  status: string;
  completed: number;
  total: number;
  score: number | null;
  created_at: string;
  metric?: string;
  dataset_id?: string;
  dataset_version?: number;
  evaluator_version?: string;
  results?: unknown;
}
interface Provider { id: string; models: string[]; external: boolean }
interface ModelResult {
  provider: string; model: string; output?: unknown; status: string; error?: unknown;
  latency_ms?: number; input_tokens?: number | null; output_tokens?: number | null; cost_usd?: number | null;
  evaluation?: Evaluation | null;
}
interface ModelRun { id: string; created_at: string; results: ModelResult[]; configuration?: { prompt?: string } }
type ModelEvent = { type: 'delta'; index: number; text: string } | { type: 'complete'; run: ModelRun } | { type: 'error'; message: string };

export function ProjectNotice() {
  return <div className="notice"><FlaskConical size={16} /><span>This demo shows synthetic records. <Link to="/workspace">Open a private project</Link> to manage your own.</span></div>;
}

export function EvaluationsPage({ project }: { project: Project }) {
  const preview = !canWriteProject(project);
  const [params] = useSearchParams();
  const traceId = params.get('trace_id') ?? '';
  const example = project.is_demo && !traceId && params.get('example') === 'groundedness' ? demoGroundedness : undefined;
  const [metric, setMetric] = useState('groundedness');
  const [result, setResult] = useState<Evaluation>();
  const focusedResult = useRef<HTMLDivElement>(null);
  const [judgeProvider, setJudgeProvider] = useState('openai');
  const providers = useApi<Provider[]>(!preview && metric === 'judge' ? projectPath(project.id, '/playground/providers') : undefined);
  const evaluations = useApi<Evaluation[]>(projectPath(project.id, '/evaluations', { trace_id: traceId }), 20_000);
  useEffect(() => { if (result) focusedResult.current?.focus(); }, [result]);
  return <><PageHeading title="Evaluations" description="Run a quality check and inspect the evidence behind its score." actions={traceId && <Link className="button" to={'/traces/' + encodeURIComponent(traceId)}>Back to trace <ArrowRight size={15} /></Link>} />
    {preview && <div className="notice"><FlaskConical size={16} /><span>{example ? 'This synthetic refund example uses an offline evaluator. Run the preview to see the evidence behind each claim.' : 'Offline previews are available without saving an evaluation.'}</span></div>}
    <div className="settings-grid evaluation-grid">
      <FormPanel title={preview ? 'Preview evaluation' : 'Run evaluation'} submit={preview ? 'Run preview' : 'Run evaluation'} success="Evaluation returned." onSubmit={async form => {
        const criteria = get(form, 'criterion');
        const rawSchema = get(form, 'schema');
        const payload = {
          metric, output: get(form, 'output') || undefined, reference: get(form, 'reference') || undefined,
          context: lines(get(form, 'context')), trace_id: traceId || undefined,
          schema: rawSchema ? JSON.parse(rawSchema) : undefined,
          criterion: criteria || undefined, score: metric === 'human' ? Number(form.get('score')) : undefined,
          send_to_provider: metric === 'judge' && form.has('consent'), model: get(form, 'model') || undefined, provider: metric === 'judge' ? judgeProvider : undefined,
        };
        setResult(await write<Evaluation>(projectPath(project.id, preview ? '/evaluations/preview' : '/evaluations'), payload));
        if (!preview) evaluations.reload();
      }}>
        <label>Evaluator<Select value={metric} onChange={event => setMetric(event.target.value)}>{metrics.filter(([id]) => !preview || !['human', 'judge'].includes(id)).map(([id, name]) => <option key={id} value={id}>{name}</option>)}</Select></label>
        {metric !== 'human' && <label>Output<textarea name="output" rows={3} defaultValue={example?.output} required={!traceId} placeholder={traceId ? 'Use captured trace output' : 'Paste a model response'} /></label>}
        {metric === 'groundedness' && <label>Reference context<textarea name="context" rows={4} defaultValue={example?.context} placeholder="Add one evidence excerpt per line" /></label>}
        {['exact_match', 'similarity', 'contains'].includes(metric) && <label>Reference<textarea name="reference" rows={3} required /></label>}
        {metric === 'json_schema' && <label>Expected JSON schema<textarea name="schema" rows={4} spellCheck={false} required /></label>}
        {metric === 'human' && <label>Score (0 to 1)<input type="number" step="0.01" min="0" max="1" name="score" required /></label>}
        {['human', 'judge'].includes(metric) && <label>Criterion<input name="criterion" required={metric === 'judge'} /></label>}
        {metric === 'judge' && <><label>Judge provider<Select value={judgeProvider} onChange={event => setJudgeProvider(event.target.value)}><option value="">Select a provider</option>{providers.data?.filter(item => item.id !== 'local').map(item => <option key={item.id}>{item.id}</option>)}</Select></label>
          <label>Judge model<Select name="model" required>{providers.data?.find(item => item.id === judgeProvider)?.models.map(model => <option key={model}>{model}</option>)}</Select></label><label className="check-field"><input type="checkbox" name="consent" required /> Allow this evaluation to send the provided content to the configured model provider.</label></>}
      </FormPanel>
      <div className="stack">
        {result && <div ref={focusedResult} tabIndex={-1} role="region" aria-label="Evaluation result"><EvaluationDetail item={result} /></div>}
        <section className="panel">
          <SectionHeading title={traceId ? 'Trace evaluations' : 'Evaluation history'} />
          <ErrorMessage message={evaluations.error} retry={evaluations.reload} />{evaluations.loading && <Loading />}
          {evaluations.data?.length ? <div className="table-scroll"><table className="data-table">
            <thead><tr><th>Evaluator</th><th>Status</th><th className="right">Score</th><th>Run at <small>UTC</small></th></tr></thead>
            <tbody>{evaluations.data.map((item, index) => <tr key={item.id ?? index}><td><button className="text-button" onClick={() => setResult(item)}>{metricTitle(item.metric)} <ArrowRight size={14} /></button></td><td><Status status={item.status} /></td><td className="mono right">{formatPercent(item.score)}</td><td>{item.created_at ? showDate(item.created_at) : '—'}</td></tr>)}</tbody>
          </table></div> : evaluations.data && <Empty title="No evaluation runs">Run a quality check to inspect a result.</Empty>}
        </section>
      </div>
    </div>
  </>;
}

function EvaluationDetail({ item }: { item: Evaluation }) {
  return <section className="panel"><SectionHeading title={metricTitle(item.metric)} description={item.version ? 'Evaluator ' + item.version : 'Evaluation result'} actions={<Status status={item.status} />} />
    <div className="result-content"><div className="result-score">{formatPercent(item.score)}</div><p>{item.explanation}</p>
      {item.claims?.length ? <div className="claim-list">{item.claims.map((claim, i) => <article key={i}><div><strong>{claim.claim}</strong><Status status={claim.status} /></div>{claim.evidence != null && <ValueBlock value={claim.evidence} />}</article>)}</div> : null}
      {item.trace_id && <Link className="text-button" to={'/traces/' + encodeURIComponent(item.trace_id)}>Inspect trace <ArrowRight size={14} /></Link>}
    </div>
  </section>;
}

export function ExperimentsPage({ project }: { project: Project }) {
  const canWrite = canWriteProject(project);
  const path = projectPath(project.id, '/experiments');
  const runs = useApi<Experiment[]>(path, 5_000);
  const datasets = useApi<Dataset[]>(canWrite ? projectPath(project.id, '/datasets') : undefined);
  const prompts = useApi<Prompt[]>(canWrite ? projectPath(project.id, '/prompts') : undefined);
  const providers = useApi<Provider[]>(canWrite ? projectPath(project.id, '/playground/providers') : undefined);
  const [selected, setSelected] = useState('');
  const [source, setSource] = useState('local');
  const [retryError, setRetryError] = useState('');
  const experiment = useApi<Experiment>(selected ? path + '/' + encodeURIComponent(selected) : undefined, 5_000);
  const prior = runs.data?.filter(item => item.id !== selected && item.status === 'completed' && item.score != null) ?? [];
  return <><PageHeading title="Experiments" description="Run a versioned dataset through a repeatable evaluation and track its results." />
    {project.is_demo && <ProjectNotice />}
    <div className={canWrite ? 'settings-grid' : 'stack'}>
      <div className="stack">
        <section className="panel"><SectionHeading title="Experiment runs" actions={<button className="button" onClick={runs.reload}><RefreshCw size={14} /> Refresh</button>} />
          <ErrorMessage message={runs.error} retry={runs.reload} />{runs.loading && <Loading />}
          {runs.data?.length ? <div className="table-scroll"><table className="data-table"><thead><tr><th>Run</th><th>Status</th><th className="right">Progress</th><th className="right">Score</th></tr></thead><tbody>
            {runs.data.map(item => <tr key={item.id}><td><button className="text-button" onClick={() => setSelected(item.id)}>{item.name} <ArrowRight size={14} /></button></td><td><Status status={item.status} /></td><td className="mono right">{item.completed} / {item.total}</td><td className="mono right">{formatPercent(item.score)}</td></tr>)}
          </tbody></table></div> : runs.data && <Empty title="No experiment runs">{canWrite ? 'Create an experiment from an evaluation dataset.' : 'Experiment results for this project appear here.'}</Empty>}
        </section>
        <ErrorMessage message={experiment.error || retryError} retry={experiment.reload} />
        {experiment.data && <section className="panel"><SectionHeading title={experiment.data.name} description={(experiment.data.metric ? metricTitle(experiment.data.metric) + ' · ' : '') + formatPercent(experiment.data.score)} actions={<a className="button" href={'/api' + path + '/' + encodeURIComponent(experiment.data.id) + '/export'} download><Download size={15} /> Export results</a>} />
          <div className="result-content">
            {prior.length > 0 && experiment.data.status === 'completed' && <Comparison key={experiment.data.id} path={path} item={experiment.data} prior={prior.filter(item =>
              item.metric === experiment.data?.metric && item.dataset_id === experiment.data?.dataset_id && item.dataset_version === experiment.data?.dataset_version && item.evaluator_version === experiment.data?.evaluator_version)} />}
            <ValueBlock value={experiment.data.results} />
            {canWrite && experiment.data.status === 'failed' && <button className="button" onClick={() => {
              setRetryError('');
              void write(path + '/' + encodeURIComponent(selected) + '/retry').then(() => { runs.reload(); experiment.reload(); }).catch(cause => setRetryError(cause instanceof Error ? cause.message : 'Retry failed.'));
            }}>Retry failed run</button>}
          </div>
        </section>}
      </div>
      {canWrite && <FormPanel title="New experiment" submit="Queue experiment" onSubmit={async form => {
        const item = await write<Experiment>(path, {
          name: get(form, 'name'), dataset_id: get(form, 'dataset'), metric: get(form, 'metric'), provider: source,
          model: get(form, 'model') || undefined, prompt_id: get(form, 'prompt') || undefined,
          dataset_version: get(form, 'dataset_version') ? Number(form.get('dataset_version')) : undefined,
          prompt_version: get(form, 'prompt_version') ? Number(form.get('prompt_version')) : undefined,
          send_to_provider: form.has('consent'),
        });
        setSelected(item.id);
        runs.reload();
      }}>
        <label>Name<input name="name" required placeholder="Support regression test" /></label>
        <label>Dataset<Select name="dataset" required><option value="">Select a dataset</option>{datasets.data?.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</Select></label>
        <label>Dataset version<input type="number" min="1" name="dataset_version" placeholder="Latest" /></label>
        <label>Evaluator<Select name="metric">{metrics.filter(([id]) => !['json_schema', 'human', 'judge'].includes(id)).map(([id, title]) => <option key={id} value={id}>{title}</option>)}</Select></label>
        <label>Prompt<Select name="prompt"><option value="">No prompt template</option>{prompts.data?.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</Select></label>
        <label>Prompt version<input type="number" name="prompt_version" min="1" placeholder="Latest" /></label>
        <label>Provider<Select value={source} onChange={event => setSource(event.target.value)}><option value="local">Local</option>{providers.data?.filter(item => item.id !== 'local').map(item => <option key={item.id}>{item.id}</option>)}</Select></label>
        {source !== 'local' && <><label>Model<Select name="model">{providers.data?.find(item => item.id === source)?.models.map(model => <option key={model}>{model}</option>)}</Select></label><label className="check-field"><input name="consent" type="checkbox" required /> Send dataset inputs to the selected provider.</label></>}
      </FormPanel>}
    </div>
  </>;
}

function Comparison({ path, item, prior }: { path: string; item: Experiment; prior: Experiment[] }) {
  const [selected, setSelected] = useState('');
  const comparison = useApi<{ score_delta: number | null; regressions: number; comparable_rows: number }>(selected ? path + '/compare?baseline=' + encodeURIComponent(selected) + '&candidate=' + encodeURIComponent(item.id) : undefined);
  if (!prior.length) return null;
  const delta = comparison.data?.score_delta;
  return <div className="compare-results"><label>Compare score<Select value={selected} onChange={event => setSelected(event.target.value)}><option value="">Choose a compatible baseline</option>{prior.map(run => <option key={run.id} value={run.id}>{run.name}</option>)}</Select></label>
    <ErrorMessage message={comparison.error} retry={comparison.reload} />
    {comparison.data && <div className="result-inline">{delta != null && <strong>{delta > 0 ? '+' : ''}{(100 * delta).toFixed(1)} percentage points</strong>}<span>{comparison.data.regressions} regressions in {comparison.data.comparable_rows} comparable examples</span></div>}
  </div>;
}

export function PlaygroundPage({ project }: { project: Project }) {
  const canCompare = project.is_demo || canWriteProject(project);
  const path = projectPath(project.id, '/playground');
  const providers = useApi<Provider[]>(canCompare ? path + '/providers' : undefined);
  const history = useApi<ModelRun[]>(path + '/runs');
  const [first, setFirst] = useState('local');
  const [second, setSecond] = useState('local');
  const [evaluator, setEvaluator] = useState('');
  const [run, setRun] = useState<ModelRun>();
  const [streaming, setStreaming] = useState<{ provider: string; model: string; text: string }[]>();
  const needsConsent = [first, second].some(id => providers.data?.find(item => item.id === id)?.external);
  return <><PageHeading title="Model playground" description="Send equivalent inputs to two model configurations and compare their outputs." />
    {project.is_demo && <div className="notice"><FlaskConical size={16} /> Demo comparison uses local deterministic models and keeps no submission history.</div>}
    <ErrorMessage message={providers.error || history.error} retry={() => { providers.reload(); history.reload(); }} />
    {!canCompare && <div className="notice">Viewers can open saved comparisons. Running a new comparison requires write access.</div>}
    {canCompare && <FormPanel title="Compare two configurations" submit="Run comparison" success="Comparison returned." onSubmit={async form => {
      const variants = [{ provider: first, model: get(form, 'first_model') }, { provider: second, model: get(form, 'second_model') }];
      if (!variants.every(item => item.model)) throw new Error('Choose a model for each configuration.');
      const payload = {
        prompt: get(form, 'prompt'), system_prompt: get(form, 'system_prompt') || undefined,
        temperature: get(form, 'temperature') ? Number(form.get('temperature')) : undefined, variants, send_to_provider: form.has('consent'),
        evaluation_metric: evaluator || undefined, reference: get(form, 'reference') || undefined, context: lines(get(form, 'context')),
      };
      setRun(undefined);
      if (variants.some(item => ['openai', 'ollama'].includes(item.provider))) {
        let completed: ModelRun | undefined;
        setStreaming(variants.map(item => ({ ...item, text: '' })));
        try {
          await stream<ModelEvent>(path + '/runs/stream', payload, event => {
            if (event.type === 'error') throw new Error(event.message);
            if (event.type === 'complete') completed = event.run;
            if (event.type === 'delta') setStreaming(previous => previous?.map((item, index) => index === event.index
              ? { ...item, text: item.text + event.text }
              : item));
          });
          if (!completed) throw new Error('The comparison stream ended before the finished results arrived.');
          setRun(completed);
        } finally {
          setStreaming(undefined);
        }
      } else {
        setRun(await write<ModelRun>(path + '/runs', payload));
      }
      history.reload();
    }}>
      <div className="form-grid">
        <label>System prompt<textarea name="system_prompt" rows={3} placeholder="Optional instructions" /></label>
        <label>User prompt<textarea name="prompt" rows={3} required placeholder="Explain what the model should do" /></label>
        <ModelPicker group="first" title="First configuration" provider={first} providers={providers.data ?? []} change={setFirst} />
        <ModelPicker group="second" title="Second configuration" provider={second} providers={providers.data ?? []} change={setSecond} />
      </div>
      <div className="form-grid"><label>Evaluate each response<Select value={evaluator} onChange={event => setEvaluator(event.target.value)}><option value="">No evaluation</option><option value="groundedness">Groundedness</option><option value="exact_match">Exact match</option><option value="similarity">Lexical similarity</option></Select></label>
        {evaluator === 'groundedness' && <label>Reference context<textarea name="context" rows={2} placeholder="One evidence excerpt per line" /></label>}
        {['exact_match', 'similarity'].includes(evaluator) && <label>Reference output<textarea name="reference" rows={2} required /></label>}
      </div>
      {needsConsent && <><label>Temperature<input type="number" name="temperature" min="0" max="1" step="0.05" placeholder="Provider default" /></label><label className="check-field"><input name="consent" type="checkbox" required /> Allow AgentTrace to send these prompts to the selected providers.</label></>}
    </FormPanel>}
    {streaming && <div className="top-gap"><div className="notice" role="status">Waiting for completed model responses. Partial output appears as it arrives.</div><div className="form-grid">
      {streaming.map((item, index) => <section className="panel" key={index}><SectionHeading title={item.model} description={item.provider} /><div className="result-content">
        {item.text ? <ValueBlock value={item.text} /> : <p className="muted">Waiting for output…</p>}
      </div></section>)}
    </div></div>}
    {run && <div className="form-grid top-gap">{run.results.map((item, index) => <section className="panel" key={index}>
      <SectionHeading title={item.model} description={item.provider} actions={<Status status={item.status} />} />
      <div className="result-content"><div className="result-inline"><span>Latency <strong>{formatDuration(item.latency_ms)}</strong></span><span>Tokens <strong>{formatCount(item.input_tokens)} / {formatCount(item.output_tokens)}</strong></span><span>Cost <strong>{formatCost(item.cost_usd, true)}</strong></span>{item.evaluation && <span>Evaluation <strong>{formatPercent(item.evaluation.score)}</strong></span>}</div><ValueBlock value={item.error ?? item.output} />{item.evaluation?.explanation && <p>{item.evaluation.explanation}</p>}</div>
    </section>)}</div>}
    {history.data && history.data.length > 0 && <section className="panel top-gap"><SectionHeading title="Saved runs" /><div className="link-list">{history.data.map(item => <button key={item.id} onClick={() => setRun(item)}><Play size={14} /><span>{item.configuration?.prompt?.slice(0, 70) ?? showDate(item.created_at)}</span><ArrowRight size={14} /></button>)}</div></section>}
  </>;
}

function ModelPicker({ group, title, providers, provider, change }: { group: string; title: string; providers: Provider[]; provider: string; change: (value: string) => void }) {
  const models = providers.find(item => item.id === provider)?.models ?? [];
  return <fieldset className="model-picker"><legend>{title}</legend>
    <label>Provider<Select value={provider} onChange={event => change(event.target.value)}>{providers.map(item => <option key={item.id}>{item.id}</option>)}</Select></label>
    <label>Model<Select key={provider + models.join('-')} name={group + '_model'} defaultValue={models[group === 'second' ? 1 : 0] ?? models[0]} required>{models.map(model => <option key={model}>{model}</option>)}</Select></label>
  </fieldset>;
}
