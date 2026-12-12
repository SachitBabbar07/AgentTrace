import { useState, type ReactNode } from 'react';
import { ArrowRight, KeyRound, Settings2 } from 'lucide-react';
import { Link } from 'react-router-dom';
import { projectPath, useApi, write } from './api';
import { CopyButton, Empty, ErrorMessage, FormPanel, Loading, PageHeading, SectionHeading, Select } from './components';
import { canManageProject, showDate, type Project, type User, type Workspace } from './trace-model';

interface Key { id: string; name: string; prefix: string; created_at: string; revoked_at?: string | null; environment?: string | null; api_key?: string }
interface Member { id?: string; user_id?: string; email: string; name?: string; role: string }
const value = (form: FormData, field: string) => String(form.get(field) ?? '');

export function DemoReadOnly({ children = 'Open a private workspace to manage its configuration.', title = 'Demo workspace is read-only', action }: { children?: string; title?: string; action?: ReactNode }) {
  return <section className="panel"><Empty title={title} action={action ?? <Link className="button primary" to="/workspace">Open workspaces <ArrowRight size={15} /></Link>}>{children}</Empty></section>;
}

export function KeysPage({ project }: { project: Project }) {
  const path = projectPath(project.id, '/keys');
  const canManage = canManageProject(project);
  const keys = useApi<Key[]>(canManage ? path : undefined);
  const [secret, setSecret] = useState('');
  const [error, setError] = useState('');
  const [pending, setPending] = useState('');
  const [confirmation, setConfirmation] = useState<{ key: Key; rotate: boolean }>();
  async function change(key: Key, rotate: boolean) {
    setPending(key.id);
    setError('');
    try {
      const endpoint = path + '/' + encodeURIComponent(key.id);
      if (rotate) {
        const replacement = await write<Key>(endpoint + '/rotate');
        setSecret(replacement.api_key ?? '');
      } else await write(endpoint, undefined, 'DELETE');
      keys.reload();
      setConfirmation(undefined);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Key operation failed.');
    } finally {
      setPending('');
    }
  }
  return <><PageHeading title="API keys" description="Issue project-scoped credentials for SDK and OpenTelemetry ingestion." actions={<Link className="button" to="/guide"><KeyRound size={15} /> Integration guide</Link>} />
    {project.is_demo ? <DemoReadOnly>API keys are available in your private projects.</DemoReadOnly>
      : !canManage ? <section className="panel"><Empty title="Administrator access required">Only workspace owners and administrators can manage API keys.</Empty></section> : <>
      {secret && <section className="panel issued-key" role="status"><div><strong>Copy your new key</strong><p>AgentTrace displays the full value once.</p><code>{secret}</code></div><CopyButton value={secret} /><button type="button" className="button" onClick={() => setSecret('')}>Dismiss</button></section>}
      <div className="settings-grid">
        <section className="panel"><SectionHeading title="Project keys" description="Revocation takes effect on the next ingest request." /><ErrorMessage message={keys.error} retry={keys.reload} /><ErrorMessage message={error} />
          {keys.loading && <Loading />}{keys.data?.length ? <div className="table-scroll"><table className="data-table"><thead><tr><th>Name</th><th>Prefix</th><th>Status</th><th>Issued</th><th><span className="sr-only">Actions</span></th></tr></thead><tbody>
            {keys.data.map(key => <tr key={key.id}><td>{key.name}</td><td className="mono">{key.prefix}…</td><td>{key.revoked_at ? 'Revoked' : 'Active'}</td><td className="mono">{showDate(key.created_at, true)}</td><td>{!key.revoked_at && <div className="row-actions"><button type="button" className="text-button" onClick={() => setConfirmation({ key, rotate: true })}>Rotate</button><button type="button" className="text-button destructive" onClick={() => setConfirmation({ key, rotate: false })}>Revoke</button></div>}</td></tr>)}
          </tbody></table></div> : keys.data && <Empty title="No credentials">Create a key to connect an application.</Empty>}
          {confirmation && <div className="confirmation" role="alert"><strong>{confirmation.rotate ? 'Rotate ' : 'Revoke '}{confirmation.key.name}?</strong><p>The current credential stops accepting events immediately.</p><button className="button" onClick={() => setConfirmation(undefined)}>Cancel</button> <button className="button danger" disabled={pending !== ''} onClick={() => void change(confirmation.key, confirmation.rotate)}>{confirmation.rotate ? 'Rotate key' : 'Revoke key'}</button></div>}
        </section>
        <FormPanel title="New key" submit="Create key" onSubmit={async form => {
          const environment = value(form, 'environment');
          const issued = await write<Key>(path, { name: value(form, 'name'), ...(environment ? { environment } : {}) });
          setSecret(issued.api_key ?? '');
          keys.reload();
        }}><label>Name<input name="name" placeholder="Production collector" required maxLength={90} /></label>
          <label>Environment<Select name="environment"><option value="">All project environments</option>{project.environments.map(item => <option key={item}>{item}</option>)}</Select></label>
        </FormPanel>
      </div>
    </>}
  </>;
}

export function ProjectSettings({ project, select }: { project: Project; select: (project: Project) => void }) {
  const canManage = canManageProject(project);
  return <><PageHeading title="Project settings" description="Manage project metadata and environments." actions={<Link className="button" to="/workspace"><Settings2 size={15} /> Workspaces</Link>} />
    {project.is_demo ? <DemoReadOnly /> : <div className="settings-grid"><FormPanel title="General" submit={canManage ? 'Save project' : undefined} onSubmit={async form => {
      const environments = value(form, 'environments').split(',').map(item => item.trim()).filter(Boolean);
      select(await write<Project>(projectPath(project.id), { name: value(form, 'name'), environments }, 'PATCH'));
    }}>
      <label>Project name<input name="name" defaultValue={project.name} readOnly={!canManage} required maxLength={90} /></label>
      <label>Environments<input name="environments" defaultValue={project.environments.join(', ')} readOnly={!canManage} required />{canManage && <small>Enter comma-separated environment identifiers.</small>}</label>
      {!canManage && <p className="muted">Only workspace owners and administrators can edit project settings.</p>}
    </FormPanel><section className="panel form-panel"><h2>Identity</h2><p className="muted">Project ID</p><code className="wrap-code">{project.id}</code><p className="muted">Workspace ID</p><code className="wrap-code">{project.workspace_id}</code></section></div>}
  </>;
}

export function WorkspacePage({ user, project, select, refresh }: { user?: User; project: Project; select: (project: Project) => void; refresh: () => void }) {
  const capabilities = useApi<{ registration_enabled: boolean }>(user ? undefined : '/auth/capabilities');
  const workspaces = useApi<Workspace[]>(user ? '/workspaces' : undefined);
  const [chosen, setChosen] = useState('');
  const workspace = workspaces.data?.find(item => item.id === chosen) ?? workspaces.data?.find(item => item.id === project.workspace_id) ?? workspaces.data?.[0];
  const path = workspace ? '/workspaces/' + encodeURIComponent(workspace.id) : undefined;
  const projects = useApi<Project[]>(path ? path + '/projects' : undefined);
  const canManage = workspace?.role === 'owner' || workspace?.role === 'admin';
  const members = useApi<Member[]>(path && canManage ? path + '/members' : undefined);
  return <><PageHeading title="Workspaces" description="Organize projects and control who can access them." />
    {!user ? <DemoReadOnly title="Private workspaces" action={capabilities.data?.registration_enabled
      ? <Link className="button primary" to="/register">Create an account <ArrowRight size={15} /></Link>
      : <Link className="button primary" to="/login">Sign in to manage workspaces <ArrowRight size={15} /></Link>}>Use an account to create workspaces, manage projects, and issue API keys.</DemoReadOnly> : <>
      <ErrorMessage message={workspaces.error} retry={workspaces.reload} />{workspaces.loading && <Loading />}
      <div className="form-grid">
        <FormPanel title="New workspace" submit="Create workspace" onSubmit={async form => {
          const created = await write<Workspace>('/workspaces', { name: value(form, 'name') });
          setChosen(created.id);
          workspaces.reload();
          refresh();
        }}><label>Name<input name="name" required maxLength={90} placeholder="Observability team" /></label></FormPanel>
        {workspace && <FormPanel key={workspace.id} title="Workspace settings" submit={canManage ? 'Save workspace' : undefined} onSubmit={async form => {
          if (!path) return;
          await write(path, { name: value(form, 'name') }, 'PATCH');
          workspaces.reload();
        }}><label>Active workspace<Select value={workspace.id} onChange={event => setChosen(event.target.value)}>{workspaces.data?.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</Select></label>
          <label>Workspace name<input name="name" defaultValue={workspace.name} readOnly={!canManage} required maxLength={90} /></label><small className="muted">Your role is {workspace.role}.</small>
        </FormPanel>}
      </div>
      {path && <div className="settings-grid top-gap"><section className="panel"><SectionHeading title="Projects" /><ErrorMessage message={projects.error} retry={projects.reload} />{projects.loading && <Loading />}
        {projects.data?.length ? <div className="link-list">{projects.data.map(item => <Link to="/" key={item.id} onClick={() => select(item)}><span>{item.name}</span><ArrowRight size={16} /></Link>)}</div> : projects.data && <Empty title="No projects yet" />}
      </section>
        {canManage && <FormPanel title="New project" submit="Create project" onSubmit={async form => {
          const created = await write<Project>(path + '/projects', { name: value(form, 'name') });
          select(created);
          projects.reload();
        }}><label>Name<input name="name" required maxLength={90} placeholder="Customer support" /></label></FormPanel>}
      </div>}
      {path && canManage && <div className="settings-grid top-gap"><section className="panel"><SectionHeading title="Members" /><ErrorMessage message={members.error} retry={members.reload} />
        {members.data?.length ? <div className="table-scroll"><table className="data-table"><thead><tr><th>Email</th><th>Role</th><th><span className="sr-only">Remove</span></th></tr></thead><tbody>{members.data.map(member =>
          <MemberRow key={member.email} member={member} remove={async () => {
            const id = member.id ?? member.user_id;
            if (id) await write(path + '/members/' + encodeURIComponent(id), undefined, 'DELETE');
            members.reload();
          }} />)}</tbody></table></div> : members.data && <Empty title="No members to display" />}
      </section><FormPanel title="Add or update member" submit="Save member" onSubmit={async form => {
        await write(path + '/members', { email: value(form, 'email'), role: value(form, 'role') }, 'PUT');
        members.reload();
      }}><label>Existing account email<input type="email" name="email" required /></label><label>Role<Select name="role" defaultValue="viewer"><option value="viewer">Viewer</option><option value="developer">Developer</option><option value="admin">Administrator</option></Select></label></FormPanel></div>}
    </>}
  </>;
}

function MemberRow({ member, remove }: { member: Member; remove: () => Promise<void> }) {
  const [confirm, setConfirm] = useState(false);
  const [error, setError] = useState('');
  return <tr><td>{member.email}<ErrorMessage message={error} /></td><td>{member.role}</td><td>{member.role !== 'owner' && <>
    {confirm ? <div className="row-actions"><button className="text-button" onClick={() => setConfirm(false)}>Cancel</button><button className="text-button destructive" onClick={() => {
      void remove().catch(cause => setError(cause instanceof Error ? cause.message : 'Removal failed.'));
    }}>Confirm removal</button></div> : <button className="text-button destructive" onClick={() => setConfirm(true)}>Remove</button>}
  </>}</td></tr>;
}
