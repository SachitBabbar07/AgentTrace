import { useEffect, useRef, useState, type ReactNode } from 'react';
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
  const menu = useRef<HTMLElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const closer = useRef<HTMLButtonElement>(null);
  const main = useRef<HTMLElement>(null);
  const location = useLocation();
  const navigate = useNavigate();
  const page = groups.flatMap(group => group.items).find(item => item.path === location.pathname || item.path !== '/' && location.pathname.startsWith(item.path + '/'))?.label
    ?? ({ '/workspace': 'Workspaces', '/profile': 'Your profile' }[location.pathname] ?? 'Workspace');
  useEffect(() => {
    document.title = page + ' · AgentTrace';
  }, [page]);
  useEffect(() => {
    if (!open) return;
    closer.current?.focus();
    const mobile = window.matchMedia('(max-width: 760px)');
    function resize() { if (!mobile.matches) setOpen(false); }
    function handleKey(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        close();
        return;
      }
      if (event.key !== 'Tab') return;
      const controls = Array.from(menu.current?.querySelectorAll<HTMLElement>('a[href], button:not([disabled]), summary') ?? [])
        .filter(element => element.getClientRects().length > 0);
      const next = event.shiftKey ? controls.at(-1) : controls[0];
      const boundary = event.shiftKey ? controls[0] : controls.at(-1);
      if (document.activeElement === boundary || !menu.current?.contains(document.activeElement)) {
        event.preventDefault();
        next?.focus();
      }
    }
    mobile.addEventListener('change', resize);
    window.addEventListener('keydown', handleKey);
    return () => {
      mobile.removeEventListener('change', resize);
      window.removeEventListener('keydown', handleKey);
    };
  }, [open]);
  function close(destination: 'menu' | 'main' = 'menu') {
    setOpen(false);
    window.requestAnimationFrame(() => (destination === 'menu' ? opener : main).current?.focus());
  }
  function navigateFromMenu() { if (open) close('main'); }
  return <>
    <a className="skip-link" href="#main-content" inert={open}>Skip to content</a>
    {open && <div className="mobile-overlay" onClick={() => close()} aria-hidden="true" />}
    <aside ref={menu} id="workspace-navigation" className={'sidebar ' + (open ? 'mobile-open' : '')} role={open ? 'dialog' : undefined} aria-modal={open || undefined} aria-label="Workspace navigation">
      <div className="sidebar-head"><Link to="/" className="brand" onClick={navigateFromMenu}><Mark /><span>AgentTrace</span></Link><button ref={closer} className="icon-button mobile-close" aria-label="Close navigation" onClick={() => close()}><X size={17} /></button></div>
      <ProjectPicker project={project} user={user} select={item => { select(item); navigateFromMenu(); if (item.id !== project.id) void navigate('/'); }} />
      <nav className="sidebar-nav" aria-label="Project sections">{groups.map(group => <div className="nav-group" key={group.title}><p>{group.title}</p>{group.items.map(({ path, label, icon: Icon }) =>
        <NavLink to={path} end={path === '/'} key={path} onClick={navigateFromMenu}><Icon size={17} strokeWidth={1.75} /><span>{label}</span></NavLink>)}</div>)}</nav>
      <div className="sidebar-footer">
        <Link to="/guide" className="quickstart-link" onClick={navigateFromMenu}><BookOpen size={16} /> SDK quickstart <ArrowUpRight size={13} /></Link>
        <Link className="sidebar-user" to={user ? '/profile' : '/login'} onClick={navigateFromMenu}><span className="avatar">{user ? user.name?.slice(0, 1).toUpperCase() || 'U' : <UserRound size={16} />}</span><span><strong>{user?.name || (user ? user.email : 'Guest')}</strong><small>{user ? 'Personal profile' : 'Demo access'}</small></span><ChevronDown size={14} /></Link>
      </div>
    </aside>
    <div className="workspace-shell" inert={open}>
      <header className="topbar">
        <div className="breadcrumbs"><button ref={opener} className="icon-button mobile-menu" aria-label="Open navigation" aria-controls="workspace-navigation" aria-expanded={open} onClick={() => setOpen(true)}><Menu size={19} /></button><Link to="/workspace" className="crumb-workspace"><span className="crumb-project" /> {project.name}</Link><span className="slash" aria-hidden="true">/</span><span aria-current="page">{page}</span></div>
        <div className="top-actions"><Link className="top-docs" to="/guide" aria-label="Documentation"><BookOpen size={15} /> <span>Documentation</span></Link>{user ? <Link className="button top-auth" to="/profile"><UserRound size={15} /> Profile</Link> : <Link className="button top-auth" to="/login"><LogIn size={15} /> Sign in</Link>}</div>
      </header>
      <main ref={main} className="main-content" id="main-content" tabIndex={-1}>{children}</main>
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
