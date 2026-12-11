import { useState } from 'react';
import { ArrowRight, Database, GitBranch } from 'lucide-react';
import { projectPath, useApi, write } from './api';
import { CopyButton, Empty, ErrorMessage, FormPanel, Loading, PageHeading, SectionHeading, Select, ValueBlock } from './components';
import { get, lines, ProjectNotice, type Dataset, type Prompt } from './quality';
import { canWriteProject, formatCount, showDate, type Project } from './trace-model';

interface DatasetItem { input: unknown; expected_output?: unknown; context?: string[] }
interface DatasetDetail extends Dataset { items: DatasetItem[]; versions: { id: string; version: number; created_at: string }[] }
interface PromptVersion { id: string; version: number; template: string; variables: string[]; created_at: string }
interface PromptDetail extends Prompt { versions: PromptVersion[]; assignments: Record<string, number> }

export function DatasetsPage({ project }: { project: Project }) {
  const canWrite = canWriteProject(project);
  const path = projectPath(project.id, '/datasets');
  const datasets = useApi<Dataset[]>(path);
  const [id, setId] = useState('');
  const [version, setVersion] = useState('');
  const [inputMode, setInputMode] = useState('manual');
  const detail = useApi<DatasetDetail>(id ? path + '/' + encodeURIComponent(id) + (version ? '?version=' + encodeURIComponent(version) : '') : undefined);
  const manual = inputMode === 'manual';
  return <><PageHeading title="Datasets" description="Organize reference inputs and expected outputs into immutable evaluation datasets." />
    {project.is_demo && <ProjectNotice />}
    <div className={canWrite ? 'settings-grid' : 'stack'}>
      <div className="stack">
        <section className="panel"><SectionHeading title="Dataset library" description={datasets.data ? formatCount(datasets.data.length) + ' datasets' : undefined} />
          <ErrorMessage message={datasets.error} retry={datasets.reload} />{datasets.loading && <Loading />}
          {datasets.data?.length ? <div className="table-scroll"><table className="data-table"><thead><tr><th>Dataset</th><th>Version</th><th className="right">Examples</th><th>Created</th></tr></thead><tbody>
            {datasets.data.map(item => <tr key={item.id}><td><button className="text-button" onClick={() => { setId(item.id); setVersion(''); }}><Database size={14} /> {item.name} <ArrowRight size={14} /></button></td><td className="mono">v{item.version}</td><td className="right mono">{formatCount(item.item_count)}</td><td>{showDate(item.created_at, true)}</td></tr>)}
          </tbody></table></div> : datasets.data && <Empty title="No datasets yet">{canWrite ? 'Create a dataset or import examples from a file.' : 'Datasets for this project appear here.'}</Empty>}
        </section>
        <ErrorMessage message={detail.error} retry={detail.reload} />
        {detail.data && <section className="panel"><SectionHeading title={detail.data.name} description={detail.data.description || 'Snapshot examples'} actions={<Select aria-label="Dataset version" value={String(detail.data.version)} onChange={event => setVersion(event.target.value)}>{detail.data.versions.map(item => <option key={item.id} value={item.version}>Version {item.version}</option>)}</Select>} />
          <div className="result-content claim-list">{detail.data.items.map((item, index) => <article key={index}><h3>Example {index + 1}</h3><strong>Input</strong><ValueBlock value={item.input} /><strong>Expected output</strong><ValueBlock value={item.expected_output} />
            {item.context?.length ? <><strong>Reference context</strong><ValueBlock value={item.context.join('\n\n')} /></> : null}</article>)}</div>
        </section>}
      </div>
      {canWrite && <div className="stack">
        <FormPanel title="New dataset" submit={manual ? 'Create dataset' : 'Import dataset'} onSubmit={async form => {
          let created: Dataset;
          if (manual) {
            created = await write<Dataset>(path, { name: get(form, 'name'), description: get(form, 'description'), items: [{ input: get(form, 'input'), expected_output: get(form, 'expected') || null, context: lines(get(form, 'context')) }] });
          } else {
            const file = form.get('file');
            if (!(file instanceof File) || file.size === 0) throw new Error('Choose a dataset file.');
            if (file.size > 500_000) throw new Error('Choose a file below 500 KB.');
            created = await write<Dataset>(path + '/import', { name: get(form, 'name'), format: inputMode, content: await file.text() });
          }
          setId(created.id);
          setVersion('');
          datasets.reload();
        }}>
          <label>Source<Select value={inputMode} onChange={event => setInputMode(event.target.value)}><option value="manual">Manual example</option><option value="csv">CSV import</option><option value="json">JSON import</option></Select></label>
          <label>Name<input name="name" required /></label>
          {manual ? <><label>Description<input name="description" /></label><label>Example input<textarea name="input" rows={3} required /></label><label>Expected output<textarea name="expected" rows={3} /></label><label>Reference context<textarea name="context" rows={3} placeholder="One excerpt per line" /></label></>
            : <label>Dataset file<input type="file" name="file" accept={inputMode === 'csv' ? '.csv,text/csv' : '.json,application/json'} required /><small>Include an input field and optional expected_output and context fields.</small></label>}
        </FormPanel>
        {detail.data && <FormPanel key={detail.data.id + '/' + detail.data.version} title="Create a new version" submit="Save snapshot" onSubmit={async form => {
          const items: unknown = JSON.parse(get(form, 'items'));
          if (!Array.isArray(items)) throw new Error('Provide a JSON array of examples.');
          await write(path + '/' + encodeURIComponent(id) + '/versions', { items });
          setVersion('');
          datasets.reload();
          detail.reload();
        }}><label>Examples (JSON)<textarea name="items" rows={7} defaultValue={JSON.stringify(detail.data.items, null, 2)} spellCheck={false} required /></label></FormPanel>}
      </div>}
    </div>
  </>;
}

export function PromptsPage({ project }: { project: Project }) {
  const canWrite = canWriteProject(project);
  const path = projectPath(project.id, '/prompts');
  const prompts = useApi<Prompt[]>(path);
  const [id, setId] = useState('');
  const [version, setVersion] = useState('');
  const [compare, setCompare] = useState('');
  const [render, setRender] = useState<{ text: string; version?: number }>();
  const [actionError, setActionError] = useState('');
  const detailPath = id ? path + '/' + encodeURIComponent(id) : undefined;
  const prompt = useApi<PromptDetail>(detailPath);
  const current = prompt.data?.versions.find(item => String(item.version) === version) ?? prompt.data?.versions[0];
  const previous = prompt.data?.versions.find(item => String(item.version) === compare);
  function refresh() { prompts.reload(); prompt.reload(); }
  return <><PageHeading title="Prompts" description="Version, compare, and publish prompt templates for project environments." />
    {project.is_demo && <ProjectNotice />}
    <div className={project.is_demo ? 'stack' : 'settings-grid'}>
      <div className="stack">
        <section className="panel"><SectionHeading title="Prompt library" /><ErrorMessage message={prompts.error} retry={prompts.reload} />{prompts.loading && <Loading />}
          {prompts.data?.length ? <div className="link-list">{prompts.data.map(item => <button key={item.id} onClick={() => { setId(item.id); setVersion(''); setCompare(''); setRender(undefined); setActionError(''); }}><GitBranch size={16} /><span>{item.name}</span><code>v{item.version ?? '—'}</code><ArrowRight size={15} /></button>)}</div> : prompts.data && <Empty title="No prompt templates" />}
        </section>
        <ErrorMessage message={prompt.error || actionError} retry={prompt.reload} />
        {current && prompt.data && <section className="panel"><SectionHeading title={prompt.data.name} description={prompt.data.description || 'Version history'} actions={<Select aria-label="Prompt version" value={String(current.version)} onChange={event => setVersion(event.target.value)}>{prompt.data.versions.map(item => <option key={item.id} value={item.version}>Version {item.version}</option>)}</Select>} />
          <div className="result-content"><div className="result-inline"><span>Version ID <strong className="mono">{current.id.slice(0, 12)}</strong></span><span>Variables <strong>{current.variables.join(', ') || 'None'}</strong></span><span>Created <strong>{showDate(current.created_at)}</strong></span></div>
            <div className="tag-row">{Object.entries(prompt.data.assignments).map(([environment, number]) => <span key={environment}>{environment} · v{number}</span>)}</div>
            <ValueBlock value={current.template} /><div className="row-actions">
              <CopyButton value={current.template} label="Copy prompt" />
              {canWrite && <button className="button" onClick={() => {
                setActionError('');
                void write(detailPath + '/restore/' + current.version).then(() => { setVersion(''); refresh(); }).catch(cause => setActionError(cause instanceof Error ? cause.message : 'Restore failed.'));
              }}>Restore as new version</button>}
            </div>
            {prompt.data.versions.length > 1 && <div className="compare-results"><label>Compare with<Select value={compare} onChange={event => setCompare(event.target.value)}><option value="">Select a version</option>{prompt.data.versions.filter(item => item.version !== current.version).map(item => <option key={item.id} value={item.version}>Version {item.version}</option>)}</Select></label>{previous && <ValueBlock value={previous.template} />}</div>}
          </div>
        </section>}
        {render && <section className="panel"><SectionHeading title="Rendered prompt" description={'Snapshot v' + (render.version ?? '—')} /><div className="result-content"><ValueBlock value={render.text} /></div></section>}
      </div>
      <div className="stack">
        {canWrite && <FormPanel title="New prompt" submit="Create prompt" onSubmit={async form => {
          const created = await write<Prompt>(path, { name: get(form, 'name'), template: get(form, 'template'), description: get(form, 'description') });
          setId(created.id);
          setVersion('');
          refresh();
        }}><label>Name<input name="name" required /></label><label>Description<input name="description" /></label><label>Template<textarea name="template" rows={5} required placeholder="Answer the following question: {{question}}" /></label></FormPanel>}
        {current && detailPath && <>
          {canWrite && <FormPanel key={current.id} title="Draft a new version" submit="Save new version" onSubmit={async form => {
            await write(detailPath + '/versions', { template: get(form, 'template') }); setVersion(''); refresh();
          }}><label>Template<textarea name="template" rows={5} required defaultValue={current.template} /></label></FormPanel>}
          {canWrite && <FormPanel title="Publish selected version" submit="Publish version" onSubmit={async form => {
            await write(detailPath + '/publish', { version: current.version, environment: get(form, 'environment') }); refresh();
          }}><label>Environment<Select name="environment">{project.environments.map(item => <option key={item}>{item}</option>)}</Select></label></FormPanel>}
          <FormPanel title="Test prompt rendering" submit="Render template" success="Rendered." onSubmit={async form => {
            const variables: unknown = JSON.parse(get(form, 'variables') || '{}');
            if (!variables || typeof variables !== 'object' || Array.isArray(variables)) throw new Error('Provide variables as a JSON object.');
            setRender(await write(detailPath + '/render', { version: current.version, variables }));
          }}><label>Variables (JSON)<textarea name="variables" rows={4} placeholder={'{"question":"What is the return policy?"}'} /></label></FormPanel>
        </>}
      </div>
    </div>
  </>;
}
