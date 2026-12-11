import { useState, type FormEvent } from 'react';
import { Activity, ArrowRight, BookOpen, Code2, FlaskConical, Workflow } from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';
import { useApi, write } from './api';
import { CopyButton, ErrorMessage, FormPanel, Mark, PageHeading, SectionHeading } from './components';
import type { User } from './trace-model';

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

function PublicTopbar() {
  return <header className="public-topbar"><Link className="brand" to="/about"><Mark /> AgentTrace</Link><nav aria-label="Product"><Link className="public-docs" to="/guide" aria-label="Documentation"><BookOpen size={15} /><span>Documentation</span></Link><Link to="/login">Sign in</Link><Link className="button primary" to="/">Open demo <ArrowRight size={15} /></Link></nav></header>;
}

export function Landing() {
  return <div className="public-layout"><PublicTopbar /><main className="marketing-content">
    <section className="marketing-hero">
      <div><span className="marketing-label"><Workflow size={15} /> AI observability & evaluation</span>
      <h1>Follow every step of your agent’s execution.</h1>
      <p>Trace model calls, retrieval, and tools together. Inspect the evidence behind a run, understand its cost, and check the response against reference context.</p>
      <div className="hero-actions"><Link className="button primary" to="/">Explore the workspace <ArrowRight size={16} /></Link><Link className="button" to="/guide">Read the quickstart</Link></div></div>
      <div className="hero-diagram" aria-label="How AgentTrace collects and presents telemetry">
        <div className="diagram-head"><span><i /> Trace lifecycle</span><span>Python · OTLP</span></div>
        <div className="diagram-row"><span><Code2 size={16} /></span><div><strong>Instrument the application</strong><small>Model calls, retrieval, and tool activity</small></div></div>
        <div className="diagram-row"><span><Workflow size={16} /></span><div><strong>Record a trace</strong><small>Nested spans, durations, and token usage</small></div></div>
        <div className="diagram-row"><span><Activity size={16} /></span><div><strong>Inspect the execution</strong><small>Waterfall, payloads, and estimated costs</small></div></div>
        <div className="diagram-row"><span><FlaskConical size={16} /></span><div><strong>Evaluate the response</strong><small>Scores linked to reference evidence</small></div></div>
      </div>
    </section>
    <section className="marketing-features"><article><Workflow size={20} /><h2>See the whole execution</h2><p>Follow nested and concurrent spans. Diagnose failures with a timing waterfall and trace-scoped debugging evidence.</p><Link to="/traces">Explore traces <ArrowRight size={15} /></Link></article>
      <article><Activity size={20} /><h2>Understand usage</h2><p>Compare latency, model usage, and estimated spend using recorded telemetry. Missing usage stays visible as unknown.</p><Link to="/cost">Explore usage <ArrowRight size={15} /></Link></article>
      <article><FlaskConical size={20} /><h2>Check response quality</h2><p>Evaluate outputs against your reference data and examine the excerpts behind groundedness classifications.</p><Link to="/evaluations">Explore evaluations <ArrowRight size={15} /></Link></article></section>
  </main></div>;
}

export function Guide() {
  const quickstart = pythonExample(window.location.origin);
  return <div className="public-layout"><PublicTopbar /><main className="guide-content">
    <PageHeading title="Connect your application" description="Send your first trace with the Python SDK or an OpenTelemetry exporter." actions={<a className="button" href="/api/docs" target="_blank" rel="noreferrer"><BookOpen size={15} /> API reference</a>} />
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
