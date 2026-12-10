import { useEffect, useState, type ReactNode } from 'react';
import { Activity, ArrowUpRight, Bell, BookOpen, ChevronDown, ChevronsUpDown, CircleDollarSign, Code2, Database, FlaskConical, Folder, KeyRound, Layers3, LogIn, Menu, Plus, Settings2, Shield, SquareTerminal, UserRound, Workflow, X, type LucideIcon } from 'lucide-react';
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom';
import { Mark } from './components';
import { useApi } from './api';
import type { Project, User, Workspace } from './trace-model';

export const demoProject: Project = { id: 'demo', name: 'Support Copilot', workspace_id: 'demo', environments: ['production', 'staging', 'development'], is_demo: true };

const groups: { title: string; items: { path: string; label: string; icon: LucideIcon }[] }[] = [
  { title: 'OBSERVE', items: [{ path: '/', label: 'Overview', icon: Activity }, { path: '/traces', label: 'Traces', icon: Workflow }, { path: '/sessions', label: 'Sessions', icon: Layers3 }, { path: '/cost', label: 'Usage & cost', icon: CircleDollarSign }] },
  { title: 'EVALUATE', items: [{ path: '/evaluations', label: 'Evaluations', icon: FlaskConical }, { path: '/datasets', label: 'Datasets', icon: Database }, { path: '/experiments', label: 'Experiments', icon: Folder }, { path: '/playground', label: 'Playground', icon: SquareTerminal }, { path: '/prompts', label: 'Prompts', icon: Code2 }] },
  { title: 'OPERATE', items: [{ path: '/security', label: 'Security', icon: Shield }, { path: '/alerts', label: 'Alerts', icon: Bell }, { path: '/settings', label: 'Project settings', icon: Settings2 }, { path: '/keys', label: 'API keys', icon: KeyRound }] },
];

export function Shell({ project, user, select, children }: { project: Project; user?: User; select: (project: Project) => void; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();
  const page = groups.flatMap(group => group.items).find(item => item.path === location.pathname || item.path !== '/' && location.pathname.startsWith(item.path + '/'))?.label
    ?? ({ '/workspace': 'Workspaces', '/profile': 'Your profile' }[location.pathname] ?? 'Workspace');
  useEffect(() => {
    function hide(event: KeyboardEvent) {
      if (event.key === 'Escape') setOpen(false);
    }
    if (open) window.addEventListener('keydown', hide);
    return () => window.removeEventListener('keydown', hide);
  }, [open]);
  function close() { setOpen(false); }
  return <>
    <a className="skip-link" href="#main-content">Skip to content</a>
    {open && <button className="mobile-overlay" onClick={close} aria-label="Close navigation" />}
    <aside className={'sidebar ' + (open ? 'mobile-open' : '')} aria-label="Workspace navigation">
      <div className="sidebar-head"><Link to="/" className="brand" onClick={close}><Mark /><span>AgentTrace</span></Link><button className="icon-button mobile-close" aria-label="Close navigation" onClick={close}><X size={17} /></button></div>
      <ProjectPicker project={project} user={user} select={item => { select(item); close(); if (item.id !== project.id) void navigate('/'); }} />
      <nav className="sidebar-nav">{groups.map(group => <div className="nav-group" key={group.title}><p>{group.title}</p>{group.items.map(({ path, label, icon: Icon }) =>
        <NavLink to={path} end={path === '/'} key={path} onClick={close}><Icon size={17} strokeWidth={1.75} /><span>{label}</span></NavLink>)}</div>)}</nav>
      <div className="sidebar-footer">
        <Link to="/guide" className="quickstart-link" onClick={close}><BookOpen size={16} /> SDK quickstart <ArrowUpRight size={13} /></Link>
        <Link className="sidebar-user" to={user ? '/profile' : '/login'} onClick={close}><span className="avatar">{user ? user.name?.slice(0, 1).toUpperCase() || 'U' : <UserRound size={16} />}</span><span><strong>{user?.name || (user ? user.email : 'Guest')}</strong><small>{user ? 'Personal profile' : 'Demo access'}</small></span><ChevronDown size={14} /></Link>
      </div>
    </aside>
    <div className="workspace-shell">
      <header className="topbar">
        <div className="breadcrumbs"><button className="icon-button mobile-menu" aria-label="Open navigation" aria-expanded={open} onClick={() => setOpen(true)}><Menu size={19} /></button><Link to="/workspace" className="crumb-workspace"><span className="crumb-project" /> {project.name}</Link><span className="slash">/</span><span aria-current="page">{page}</span></div>
        <div className="top-actions"><Link className="top-docs" to="/guide" aria-label="Documentation"><BookOpen size={15} /> <span>Documentation</span></Link>{user ? <Link className="button top-auth" to="/profile"><UserRound size={15} /> Profile</Link> : <Link className="button top-auth" to="/login"><LogIn size={15} /> Sign in</Link>}</div>
      </header>
      <main className="main-content" id="main-content">{children}</main>
    </div>
  </>;
}

function ProjectPicker({ project, user, select }: { project: Project; user?: User; select: (project: Project) => void }) {
  const [open, setOpen] = useState(false);
  const workspaces = useApi<Workspace[]>(user && open ? '/workspaces' : undefined);
  return <details className="project-picker" open={open} onToggle={event => setOpen(event.currentTarget.open)}>
    <summary><span className="project-icon"><SquareTerminal size={18} strokeWidth={1.8} /></span><span className="project-info"><strong>{project.name}</strong><small>{project.is_demo ? 'Demo project' : 'Active project'}</small></span><ChevronsUpDown size={14} /></summary>
    <div className="popover project-menu">
      <button className="project-option" onClick={() => { select(demoProject); setOpen(false); }}><SquareTerminal size={15} /> Support Copilot demo</button>
      {workspaces.data?.map(workspace => <ProjectOptions key={workspace.id} workspace={workspace} select={chosen => { select(chosen); setOpen(false); }} />)}
      <Link className="project-option" to={user ? '/workspace' : '/register'} onClick={() => setOpen(false)}><Plus size={15} /> {user ? 'Manage workspaces' : 'Create workspace'}</Link>
    </div>
  </details>;
}

function ProjectOptions({ workspace, select }: { workspace: Workspace; select: (project: Project) => void }) {
  const projects = useApi<Project[]>('/workspaces/' + encodeURIComponent(workspace.id) + '/projects');
  return <div className="project-menu-group"><p>{workspace.name}</p>{projects.data?.map(project => <button className="project-option" key={project.id} onClick={() => select(project)}><Folder size={15} /> {project.name}</button>)}</div>;
}
