import { useState, type ReactNode } from 'react';
import { Link, NavLink, useLocation } from 'react-router-dom';
import { Activity, BarChart3, Bell, ChevronRight, Clapperboard, FlaskConical, LayoutDashboard,
  List, Menu, Moon, Settings, Sun, UserRound } from 'lucide-react';
import { useAccount } from '../../providers/Account';
import { usePreferences } from '../../providers/Preferences';
import { Button, Modal, Status } from '../ui';

const groups = [
  { label: 'Workspace', links: [
    { to: '/', label: 'Overview', icon: LayoutDashboard },
    { to: '/detection', label: 'Video Analysis', icon: Clapperboard },
    { to: '/monitoring', label: 'Monitoring', icon: Activity },
    { to: '/alerts', label: 'Event Log', icon: List },
  ] },
  { label: 'Research', links: [
    { to: '/analytics', label: 'Analytics', icon: BarChart3 },
    { to: '/models', label: 'Model Laboratory', icon: FlaskConical },
  ] },
  { label: 'Account', links: [
    { to: '/account', label: 'My Account', icon: UserRound },
    { to: '/notifications', label: 'Notifications', icon: Bell },
  ] },
];
const settings = { to: '/settings', label: 'Settings', icon: Settings };
const routes = [...groups.flatMap(group => group.links), settings];

function Brand({ dismiss }: { dismiss?: () => void }) {
  return <Link to="/" className="brand" onClick={dismiss} aria-label="AnomalyGuard AI overview">
    <span className="brand-mark" aria-hidden>
      <svg viewBox="0 0 28 28" width="20" height="20" fill="none">
        <path d="M4 20 12.2 6l4.2 7.1m1.5 2.8 2.4 4.1M9 20l4.4-7.6L18 20m1.5-9h4.3m-2.1-2.1v4.2" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    </span>
    <span>AnomalyGuard <b>AI</b></span>
  </Link>;
}

function Navigation({ dismiss }: { dismiss?: () => void }) {
  const link = ({ to, label, icon: Icon }: typeof settings) =>
    <NavLink key={to} to={to} title={label} end onClick={dismiss} className="nav-link">
      <Icon size={18} strokeWidth={1.65} aria-hidden /><span>{label}</span>
    </NavLink>;
  return <nav className="sidebar-nav" aria-label="Primary navigation">
    {groups.map(group => <div className="nav-group" key={group.label}>
      <div className="nav-caption">{group.label}</div>
      {group.links.map(link)}
    </div>)}
    <div className="nav-footer">{link(settings)}</div>
  </nav>;
}

export default function Workspace({ children }: { children: ReactNode }) {
  const [menu, setMenu] = useState(false);
  const { pathname } = useLocation();
  const { health, healthLabel, theme, setTheme, demo, setDemo } = usePreferences();
  const { unread } = useAccount();
  const current = routes.find(route => route.to === pathname)?.label ?? (pathname === '/cameras' ? 'Sources' : 'Page');
  const connected = !!health.data;
  const themeTarget = theme === 'obsidian' ? 'Porcelain' : 'Obsidian';
  return <div className="workspace">
    <a href="#main-content" className="skip-link">Skip to content</a>
    <aside className="sidebar">
      <Brand />
      <Navigation />
    </aside>
    <div className="workspace-body">
      <header className="topbar">
        <div className="breadcrumb">
          <Button variant="quiet" className="icon-button mobile-menu" aria-label="Open navigation" onClick={() => setMenu(true)}>
            <Menu size={21} aria-hidden />
          </Button>
          <span className="breadcrumb-root">{pathname === '/cameras' ? 'Monitoring' : 'Workspace'}</span>
          <ChevronRight size={14} className="breadcrumb-separator" aria-hidden />
          <span aria-current="page">{current}</span>
        </div>
        <div className="topbar-actions">
          <Status tone={connected ? 'success' : 'neutral'}>
            {healthLabel === 'Checking' ? 'Checking backend' : 'Backend ' + healthLabel.toLowerCase()}
          </Status>
          <span className="topbar-divider" aria-hidden />
          <Link to="/notifications" className="button button-quiet icon-button notification-bell"
            aria-label={unread > 0 ? `Notifications, ${unread} unread` : 'Notifications'}>
            <Bell size={19} aria-hidden />
            {unread > 0 && <span className="notification-badge" aria-hidden>{unread > 99 ? '99+' : unread}</span>}
          </Link>
          <Button variant="quiet" className="icon-button" onClick={() => setTheme(theme === 'obsidian' ? 'porcelain' : 'obsidian')}
            title={'Switch to ' + themeTarget} aria-label={'Switch to ' + themeTarget}>
            {theme === 'obsidian' ? <Sun size={19} aria-hidden /> : <Moon size={18} aria-hidden />}
          </Button>
        </div>
      </header>
      {demo && <div className="demo-bar">
        <div><FlaskConical size={16} aria-hidden /><strong>Demo mode</strong><span>Synthetic examples</span></div>
        <Button variant="quiet" onClick={() => setDemo(false)}>Exit demo</Button>
      </div>}
      <main id="main-content" className="main-content" tabIndex={-1}>{children}</main>
    </div>
    {menu && <Modal title="Navigation" dismiss={() => setMenu(false)} drawer>
      <Brand dismiss={() => setMenu(false)} />
      <Navigation dismiss={() => setMenu(false)} />
    </Modal>}
  </div>;
}
