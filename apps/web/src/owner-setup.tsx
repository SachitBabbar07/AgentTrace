import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { write } from './api';
import { ErrorMessage, Mark } from './components';
import type { Project, User } from './trace-model';

type OwnerSession = { project: Project; user: User };

export function OwnerSetupPage({ onSetup }: { onSetup: (session: OwnerSession) => void }) {
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const password = String(fields.get('password'));
    if (password !== fields.get('confirmation')) {
      setError('The two passwords must match.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const session = await write<OwnerSession>('/auth/owner-setup', {
        code: String(fields.get('code')).trim(),
        name: String(fields.get('name')).trim(),
        email: String(fields.get('email')).trim(),
        password,
      });
      onSetup(session);
      void navigate('/workspace', { replace: true });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Setup could not be completed. Please try again.');
    } finally {
      setBusy(false);
    }
  }

  return <div className="public-layout"><main className="auth-main">
    <form className="panel auth-form" onSubmit={event => void submit(event)}>
      <Mark /><h1>Set up owner access</h1>
      <p>Use your one-time setup code to create your account and a private workspace.</p>
      <label>Setup code<input name="code" type="password" autoComplete="off" minLength={43} maxLength={43} required /></label>
      <label>Display name<input name="name" autoComplete="name" maxLength={120} required /></label>
      <label>Email<input name="email" type="email" autoComplete="username" maxLength={254} required /></label>
      <label>New password<input name="password" type="password" aria-describedby="owner-password-hint" autoComplete="new-password" minLength={12} maxLength={128} required /></label>
      <small id="owner-password-hint">Use at least 12 characters.</small>
      <label>Confirm password<input name="confirmation" type="password" autoComplete="new-password" minLength={12} maxLength={128} required /></label>
      <ErrorMessage message={error} />
      <button type="submit" className="button primary" disabled={busy}>{busy ? 'Setting up…' : 'Create owner account'}</button>
      <Link to="/login">Already have an account? Sign in</Link>
    </form>
  </main></div>;
}
