import { useState, type FormEvent } from 'react';
import { Activity, ArrowRight, BookOpen, Code2, FlaskConical, Github, Workflow } from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';
import { useApi, write } from './api';
import { CopyButton, ErrorMessage, FormPanel, Mark, PageHeading, SectionHeading } from './components';
import type { User } from './trace-model';

const projectRepository = 'https://github.com/SachitBabbar07/AgentTrace';

const pythonExample = (origin: string) => [
  'import os',
  'from agenttrace import AgentTrace',
  '',
  'client = AgentTrace(',
  '    api_key=os.environ["AGENTTRACE_API_KEY"],',
  '    base_url=os.environ.get("AGENTTRACE_BASE_URL", ' + JSON.stringify(origin) + '),',
  ')',
  '',
  'with client.start_trace("support_workflow") as run:',
  '    with run.span("retrieve_context", kind="retrieval"):',
  '        context = ["Shipping takes 2–4 business days."]',
  '',
  'client.flush()',
  'client.close()',
].join('\n');

export function PublicTopbar({ openDemo }: { openDemo?: () => void }) {
  return <header className="public-topbar">
    <Link className="brand" to="/about"><Mark /> AgentTrace</Link>
    <nav aria-label="Product">
      <Link className="public-resource" to="/guide" aria-label="Documentation"><BookOpen size={15} /><span>Documentation</span></Link>
      <a className="public-resource" href={projectRepository} aria-label="GitHub"><Github size={15} /><span>GitHub</span></a>
      <Link to="/login">Sign in</Link>
      <Link className="button primary" to="/" onClick={openDemo}>Open demo</Link>
    </nav>
  </header>;
}

export function Landing({ openDemo }: { openDemo?: () => void }) {
  return <div className="public-layout"><a className="skip-link" href="#main-content">Skip to content</a><PublicTopbar openDemo={openDemo} /><main className="marketing-content" id="main-content" tabIndex={-1}>
    <section className="marketing-hero">
      <div><span className="marketing-label"><Workflow size={15} /> AI observability & evaluation</span>
      <h1>Follow every step of your agent’s execution.</h1>
      <p>Find which step caused an agent to fail, how long it took, and whether its answer is supported by the evidence it retrieved.</p>
      <div className="hero-actions"><Link className="button primary" to="/" onClick={openDemo}>Explore the demo <ArrowRight size={16} /></Link><Link className="button" to="/guide">Read the quickstart</Link></div>
      <p className="hero-demo-note">Synthetic support-agent data. No account or API key required.</p></div>
      <div className="hero-diagram" aria-label="How AgentTrace collects and presents telemetry">
        <div className="diagram-head"><span><i /> Trace lifecycle</span><span>Python · OTLP</span></div>
        <div className="diagram-row"><span><Code2 size={16} /></span><div><strong>Instrument the application</strong><small>Model calls, retrieval, and tool activity</small></div></div>
        <div className="diagram-row"><span><Workflow size={16} /></span><div><strong>Trace one request</strong><small>Follow the run from input to output</small></div></div>
        <div className="diagram-row"><span><Activity size={16} /></span><div><strong>Inspect individual spans</strong><small>See each step’s timing, payload, and cost</small></div></div>
        <div className="diagram-row"><span><FlaskConical size={16} /></span><div><strong>Evaluate the response</strong><small>Scores linked to reference evidence</small></div></div>
      </div>
    </section>
    <section className="marketing-features" aria-label="Demo walkthrough">
      <article><Workflow size={20} /><h2>Debug a provider timeout</h2><p>Open a failed support run, select Generate answer, and inspect the error recorded for that step.</p><Link to="/traces?status=error" onClick={openDemo}>Inspect a failed run <ArrowRight size={15} /></Link></article>
      <article><Activity size={20} /><h2>Track usage and spend</h2><p>Compare model usage over time and see which runs account for the highest estimated costs.</p><Link to="/cost" onClick={openDemo}>Explore usage <ArrowRight size={15} /></Link></article>
      <article><FlaskConical size={20} /><h2>Check a refund answer</h2><p>Compare a sample response with a policy excerpt to see which claims are supported, contradicted, or unverified.</p><Link to="/evaluations?example=groundedness" onClick={openDemo}>Try an evaluation <ArrowRight size={15} /></Link></article>
    </section>
  </main></div>;
}

export function Guide({ openDemo }: { openDemo?: () => void }) {
  const quickstart = pythonExample(window.location.origin);
  return <div className="public-layout"><a className="skip-link" href="#main-content">Skip to content</a><PublicTopbar openDemo={openDemo} /><main className="guide-content" id="main-content" tabIndex={-1}>
    <PageHeading title="Connect your application" description="Send your first trace with the Python SDK or an OpenTelemetry exporter." actions={<><a className="button" href={projectRepository + '/blob/main/docs/SDK.md'}><Github size={15} /> Full SDK guide</a><a className="button" href="/api/docs" target="_blank" rel="noreferrer"><BookOpen size={15} /> API reference</a></>} />
    <div className="guide-layout"><nav className="guide-nav" aria-label="On this page"><a href="#install">Install the SDK</a><a href="#configure">Configure credentials</a><a href="#trace">Send a trace</a><a href="#otel">OpenTelemetry</a></nav>
      <div className="guide-articles">
        <section className="panel guide-section" id="install"><SectionHeading title="Install the Python SDK" /><p>From the AgentTrace repository root, install the SDK into your Python environment.</p><pre className="code-block">pip install ./packages/python-sdk</pre></section>
        <section className="panel guide-section" id="configure"><SectionHeading title="Configure your credentials" /><p>Create a private project in <Link to="/workspace">Workspaces</Link>, then generate a key in <Link to="/keys">API keys</Link>. Set <code>AGENTTRACE_API_KEY</code> in the environment of the instrumented application. Set <code>AGENTTRACE_BASE_URL</code> when your server uses a different origin.</p></section>
        <section className="panel guide-section" id="trace"><SectionHeading title="Send a trace" actions={<CopyButton value={quickstart} label="Copy Python" />} /><p>Add the SDK around your workflow and its individual steps. Use <code>flush()</code> before inspecting short-lived runs. Input and output capture require an explicit SDK setting.</p><pre className="code-block" tabIndex={0} aria-label="Python SDK example">{quickstart}</pre><Link to="/traces" className="text-button">Open trace explorer <ArrowRight size={15} /></Link></section>
        <section className="panel guide-section" id="otel"><SectionHeading title="Connect OpenTelemetry" /><p>Configure your OTLP/HTTP exporter with a project-scoped bearer key and point it to your AgentTrace server’s trace receiver. Check the API reference for the accepted transport and route.</p><a className="text-button" href="/api/docs" target="_blank" rel="noreferrer">Open API reference <ArrowRight size={15} /></a></section>
      </div>
    </div>
  </main></div>;
}

export function AuthPage({ register = false, setUser }: { register?: boolean; setUser: (user: User) => void }) {
  const navigate = useNavigate();
  const capabilities = useApi<{ registration_enabled: boolean }>('/auth/capabilities');
  const canRegister = capabilities.data?.registration_enabled === true;
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setLoading(true);
    setError('');
    try {
      const user = await write<User>('/auth/' + (register ? 'register' : 'login'), {
        email: String(form.get('email')),
        password: String(form.get('password')),
        ...(register ? { name: String(form.get('name')) } : {}),
      });
      setUser(user);
      void navigate('/workspace');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Authentication request failed.');
    } finally {
      setLoading(false);
    }
  }
  if (register && !canRegister) return <div className="public-layout"><PublicTopbar /><main className="auth-main">
    <section className="panel auth-form"><Mark /><h1>Create an account</h1>
      {capabilities.loading ? <p role="status">Checking registration availability…</p> : capabilities.error ?
        <><ErrorMessage message={capabilities.error} /><button type="button" className="button" onClick={capabilities.reload}>Retry</button></> :
        <p>Public registration is closed on this deployment. The synthetic demo is open to everyone.</p>}
      <Link to="/" className="button primary">Open demo workspace</Link><Link to="/login">Sign in</Link>
    </section>
  </main></div>;
  return <div className="public-layout"><PublicTopbar /><main className="auth-main">
    <form className="panel auth-form" onSubmit={event => void submit(event)}>
      <Mark /><h1>{register ? 'Create an account' : 'Sign in'}</h1><p>{register ? 'Start a private workspace for your agent traces.' : 'Open your AgentTrace workspace.'}</p>
      {register && <label>Full name<input name="name" autoComplete="name" required maxLength={90} /></label>}
      <label>Email<input name="email" type="email" autoComplete="email" required maxLength={254} /></label>
      <label>Password<input name="password" type="password" autoComplete={register ? 'new-password' : 'current-password'} minLength={register ? 12 : undefined} maxLength={128} required />{register && <small>Use at least 12 characters.</small>}</label>
      <ErrorMessage message={error} />
      <button className="button primary" type="submit" disabled={loading}>{loading ? 'Working…' : register ? 'Create account' : 'Sign in'}</button>
      {(register || canRegister) && <span className="muted">{register ? 'Already registered?' : 'New to AgentTrace?'} <Link to={register ? '/login' : '/register'}>{register ? 'Sign in' : 'Create an account'}</Link></span>}
    </form>
  </main></div>;
}

export function ProfilePage({ user, setUser, signOut }: { user?: User; setUser: (user: User) => void; signOut: () => void }) {
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  if (!user) return <><PageHeading title="Your profile" description="Sign in to manage your account details." /><Link className="button primary" to="/login">Sign in</Link></>;
  async function logout() {
    setBusy(true);
    setError('');
    try {
      await write('/auth/logout');
      signOut();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Logout failed.');
    } finally {
      setBusy(false);
    }
  }
  return <><PageHeading title="Your profile" description={user.email} actions={<button className="button" disabled={busy} onClick={() => void logout()}>Sign out</button>} /><ErrorMessage message={error} />
    <div className="form-grid">
      <FormPanel title="Profile" submit="Save profile" onSubmit={async form => setUser(await write<User>('/auth/me', { name: String(form.get('name')) }, 'PATCH'))}><label>Display name<input name="name" defaultValue={user.name} required maxLength={90} /></label></FormPanel>
      <FormPanel title="Change password" submit="Update password" onSubmit={async form => {
        if (form.get('password') !== form.get('confirmation')) throw new Error('New passwords must match.');
        await write('/auth/password', { current_password: String(form.get('current_password')), password: String(form.get('password')) });
      }}><label>Current password<input name="current_password" type="password" autoComplete="current-password" required /></label>
        <label>New password<input name="password" type="password" minLength={12} maxLength={128} autoComplete="new-password" required /></label>
        <label>Confirm new password<input name="confirmation" type="password" minLength={12} maxLength={128} autoComplete="new-password" required /></label>
      </FormPanel>
    </div></>;
}
