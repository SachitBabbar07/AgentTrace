import { StrictMode, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Link, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import '@fontsource-variable/inter';
import '@fontsource/ibm-plex-mono/400.css';
import '@fontsource/ibm-plex-mono/500.css';
import { ApiError, projectPath, request, useApi } from './api';
import { DatasetsPage, PromptsPage } from './catalog';
import { ErrorMessage, Loading } from './components';
import { AlertsPage, SecurityPage } from './operations';
import { OverviewPage } from './overview';
import { AuthPage, Guide, Landing, ProfilePage } from './public';
import { EvaluationsPage, ExperimentsPage, PlaygroundPage } from './quality';
import { KeysPage, ProjectSettings, WorkspacePage } from './settings';
import { demoProject, Shell } from './shell';
import { DetailPage, SessionsPage, TracesPage } from './traces';
import type { Project, User } from './trace-model';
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

function App() {
  const location = useLocation();
  const [projectId, setProjectId] = useState(storedProject);
  const [desired, setDesired] = useState<Project>();
  const [user, setUser] = useState<User>();
  const [checked, setChecked] = useState(false);
  const resolved = useApi<Project>(projectPath(projectId));
  const project = desired?.id === projectId ? desired : resolved.data ?? (projectId === 'demo' ? demoProject : undefined);

  useEffect(() => {
    let active = true;
    void request<User>('/auth/me').then(result => { if (active) setUser(result); }).catch(error => {
      if (active && error instanceof ApiError && error.status === 401) {
        setUser(undefined);
        setProjectId('demo');
        rememberProject('demo');
      }
    }).finally(() => { if (active) setChecked(true); });
    return () => { active = false; };
  }, []);

  useEffect(() => { window.scrollTo(0, 0); }, [location.pathname]);

  function select(item: Project) {
    setDesired(item);
    setProjectId(item.id);
    rememberProject(item.id);
  }

  function signOut() {
    setUser(undefined);
    select(demoProject);
  }

  const isPublic = ['/about', '/guide', '/login', '/register'].includes(location.pathname);
  if (isPublic) return <Routes>
    <Route path="/about" element={<Landing />} />
    <Route path="/guide" element={<Guide />} />
    <Route path="/login" element={user ? <Navigate replace to="/workspace" /> : <AuthPage key="login" setUser={setUser} />} />
    <Route path="/register" element={user ? <Navigate replace to="/workspace" /> : <AuthPage key="register" register setUser={setUser} />} />
  </Routes>;
  const active = project ?? demoProject;
  return <Shell project={active} user={user} select={select}>
    {!project && checked && resolved.error ? <><ErrorMessage message={resolved.error} retry={resolved.reload} /><button className="button" onClick={() => select(demoProject)}>Switch to demo</button></>
      : !project ? <Loading /> : <Routes key={active.id}>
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
        <Route path="/workspace" element={<WorkspacePage user={user} project={active} select={select} refresh={resolved.reload} />} />
        <Route path="/keys" element={<KeysPage project={active} />} />
        <Route path="/profile" element={<ProfilePage user={user} setUser={setUser} signOut={signOut} />} />
        <Route path="*" element={<><h1>Page not found</h1><Link to="/" className="button">Return to overview</Link></>} />
      </Routes>}
  </Shell>;
}

createRoot(document.getElementById('root')!).render(<StrictMode><BrowserRouter><App /></BrowserRouter></StrictMode>);
