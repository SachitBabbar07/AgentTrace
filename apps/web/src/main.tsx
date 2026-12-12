import { StrictMode, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Link, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import '@fontsource-variable/inter';
import '@fontsource/ibm-plex-mono/400.css';
import '@fontsource/ibm-plex-mono/500.css';
import { projectPath, request, useApi } from './api';
import { DatasetsPage, PromptsPage } from './catalog';
import { ErrorMessage, Loading } from './components';
import { AlertsPage, SecurityPage } from './operations';
import { OwnerSetupPage } from './owner-setup';
import { OverviewPage } from './overview';
import { AuthPage, Guide, Landing, ProfilePage } from './public';
import { EvaluationsPage, ExperimentsPage, PlaygroundPage } from './quality';
import { KeysPage, ProjectSettings, WorkspacePage } from './settings';
import { demoProject, Shell } from './shell';
import { DetailPage, SessionsPage, TracesPage } from './traces';
import type { Project, User, Workspace } from './trace-model';
import './styles.css';

function storedProject() {
  try {
    return window.sessionStorage.getItem('agenttrace-project') ?? 'demo';
  } catch {
    return 'demo';
  }
}

function rememberProject(id: string) {
  try { window.sessionStorage.setItem('agenttrace-project', id); } catch { /* The selected project remains in memory. */ }
}

const publicTitles: Record<string, string> = { '/about': 'AgentTrace · AI Observability', '/guide': 'SDK quickstart · AgentTrace', '/login': 'Sign in · AgentTrace', '/register': 'Create an account · AgentTrace', '/setup': 'Owner setup · AgentTrace' };

function App() {
  const location = useLocation();
  const [projectId, setProjectId] = useState(storedProject);
  const [desired, setDesired] = useState<Project>();
  const [user, setUser] = useState<User>();
  const [checked, setChecked] = useState(false);
  const sessionRevision = useRef(0);
  const resolved = useApi<Project>(checked || projectId === 'demo' ? projectPath(projectId) : undefined);
  const workspaceAccess = useApi<Workspace[]>(user && projectId !== 'demo' ? '/workspaces' : undefined, 20_000);
  const project = desired?.id === projectId ? desired : resolved.data ?? (projectId === 'demo' ? demoProject : undefined);

  useEffect(() => {
    const controller = new AbortController();
    const revision = sessionRevision.current;
    const current = () => !controller.signal.aborted && revision === sessionRevision.current;
    void request<User | null>('/auth/session', { signal: controller.signal }).then(result => {
      if (!current()) return;
      setUser(result ?? undefined);
      if (!result) {
        setProjectId('demo');
        rememberProject('demo');
      }
    }).catch(() => {
      // A transient check failure leaves the previously selected project available for retry.
    }).finally(() => { if (current()) setChecked(true); });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    window.scrollTo(0, 0);
    const title = publicTitles[location.pathname];
    if (title) document.title = title;
  }, [location.pathname]);

  function select(item: Project) {
    setDesired(item);
    setProjectId(item.id);
    rememberProject(item.id);
  }

  function updateIdentity(next?: User) {
    sessionRevision.current += 1;
    setUser(next);
    setChecked(true);
  }

  function signOut() {
    updateIdentity();
    select(demoProject);
  }

  const isPublic = Object.hasOwn(publicTitles, location.pathname);
  if (isPublic) return <Routes>
    <Route path="/about" element={<Landing openDemo={() => select(demoProject)} />} />
    <Route path="/guide" element={<Guide openDemo={() => select(demoProject)} />} />
    <Route path="/login" element={user ? <Navigate replace to="/workspace" /> : <AuthPage key="login" setUser={updateIdentity} />} />
    <Route path="/register" element={user ? <Navigate replace to="/workspace" /> : <AuthPage key="register" register setUser={updateIdentity} />} />
    <Route path="/setup" element={user ? <Navigate replace to="/workspace" /> : <OwnerSetupPage onSetup={({ user: owner, project: ownedProject }) => { updateIdentity(owner); select(ownedProject); }} />} />
  </Routes>;
  const active = project ? { ...project, role: workspaceAccess.data?.find(item => item.id === project.workspace_id)?.role } : demoProject;
  const checkingAccess = project && !project.is_demo && workspaceAccess.loading;
  const accessError = project && !project.is_demo && !workspaceAccess.data && workspaceAccess.error;
  return <Shell project={active} user={user} select={select}>
    {!project && checked && resolved.error ? <><ErrorMessage message={resolved.error} retry={resolved.reload} /><button className="button" onClick={() => select(demoProject)}>Switch to demo</button></>
      : accessError ? <ErrorMessage message={accessError} retry={workspaceAccess.reload} />
      : !project || checkingAccess ? <Loading /> : <Routes key={active.id}>
        <Route index element={<OverviewPage project={active} />} />
        <Route path="/cost" element={<OverviewPage project={active} costOnly />} />
        <Route path="/traces" element={<TracesPage project={active} />} />
        <Route path="/traces/:id" element={<DetailPage project={active} />} />
        <Route path="/sessions" element={<SessionsPage project={active} />} />
        <Route path="/evaluations" element={<EvaluationsPage project={active} />} />
        <Route path="/datasets" element={<DatasetsPage project={active} />} />
        <Route path="/experiments" element={<ExperimentsPage project={active} />} />
        <Route path="/prompts" element={<PromptsPage project={active} />} />
        <Route path="/playground" element={<PlaygroundPage project={active} />} />
        <Route path="/security" element={<SecurityPage project={active} />} />
        <Route path="/alerts" element={<AlertsPage project={active} />} />
        <Route path="/settings" element={<ProjectSettings project={active} select={select} />} />
        <Route path="/workspace" element={<WorkspacePage user={user} project={active} select={select} refresh={() => { resolved.reload(); workspaceAccess.reload(); }} />} />
        <Route path="/keys" element={<KeysPage project={active} />} />
        <Route path="/profile" element={<ProfilePage user={user} setUser={updateIdentity} signOut={signOut} />} />
        <Route path="*" element={<><h1>Page not found</h1><Link to="/" className="button">Return to overview</Link></>} />
      </Routes>}
  </Shell>;
}

createRoot(document.getElementById('root')!).render(<StrictMode><BrowserRouter><App /></BrowserRouter></StrictMode>);
