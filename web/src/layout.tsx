import {
  ChevronsUpDown,
  FileText,
  Hand,
  ListChecks,
  LogOut,
  type LucideIcon,
  Menu,
  Plus,
  Users,
  X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, Navigate, NavLink, Outlet, useLocation, useNavigate, useParams } from "react-router";
import { send, type Workspace } from "./api";
import { Avatar } from "./parts";
import { rememberWorkspace, useSession } from "./session";

export function Layout() {
  const { workspaceId } = useParams();
  const { workspaces, demo } = useSession();
  const { pathname } = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);
  const workspace = workspaces.find(({ id }) => id === workspaceId);

  useEffect(() => {
    setMenuOpen(false);
    window.scrollTo(0, 0);
  }, [pathname]);
  useEffect(() => {
    if (workspace) rememberWorkspace(workspace.id);
  }, [workspace?.id]);

  if (!workspace) return <Navigate to="/" replace />;
  return (
    <div className="layout">
      <a className="skip" href="#main">
        Skip to the page
      </a>
      <header className="phone-bar">
        <Link to={`/w/${workspace.id}`}>{workspace.name}</Link>
        <button type="button" onClick={() => setMenuOpen(!menuOpen)} aria-expanded={menuOpen}>
          {menuOpen ? <X size={20} /> : <Menu size={20} />} Menu
        </button>
      </header>
      <Sidebar workspace={workspace} open={menuOpen} />
      <main id="main" tabIndex={-1}>
        {demo && (
          <p className="demo">
            Demo mode: the agents' replies are scripted. The README shows how to connect a real AI
            model.
          </p>
        )}
        <Outlet key={workspace.id} />
      </main>
    </div>
  );
}

function Sidebar({ workspace, open }: { workspace: Workspace; open: boolean }) {
  const { user } = useSession();
  const navigate = useNavigate();
  const home = `/w/${workspace.id}`;

  const signOut = async () => {
    await send("POST", "/logout");
    navigate("/sign-in");
  };
  return (
    <aside className={open ? "sidebar open" : "sidebar"}>
      <Switcher workspace={workspace} />
      <nav aria-label="Workspace">
        <Item to={home} icon={ListChecks} label="Runs" />
        <Item to={`${home}/waiting`} icon={Hand} label="Needs you" count={workspace.waiting} />
        <Item to={`${home}/documents`} icon={FileText} label="Documents" />
        {!workspace.personal && <Item to={`${home}/team`} icon={Users} label="Team" />}
      </nav>
      <div className="me">
        <NavLink to={`${home}/account`}>
          <Avatar name={user.name} />
          <span>{user.name}</span>
        </NavLink>
        <button type="button" onClick={signOut} aria-label="Sign out" title="Sign out">
          <LogOut size={18} />
        </button>
      </div>
    </aside>
  );
}

interface ItemProps {
  to: string;
  icon: LucideIcon;
  label: string;
  count?: number;
}

function Item({ to, icon: Icon, label, count }: ItemProps) {
  return (
    <NavLink to={to} end>
      <Icon size={18} />
      {label}
      {!!count && <span className="count">{count}</span>}
    </NavLink>
  );
}

function Switcher({ workspace }: { workspace: Workspace }) {
  const { workspaces } = useSession();
  const { pathname } = useLocation();
  const list = useRef<HTMLDetailsElement>(null);

  useEffect(() => {
    if (list.current) list.current.open = false;
  }, [pathname]);
  return (
    <details className="switcher" ref={list}>
      <summary>
        <span>
          <strong>{workspace.name}</strong>
          <small>{workspace.personal ? "Only you" : "Team workspace"}</small>
        </span>
        <ChevronsUpDown size={18} />
      </summary>
      <ul>
        {workspaces
          .filter(({ id }) => id !== workspace.id)
          .map(({ id, name, waiting }) => (
            <li key={id}>
              <Link to={`/w/${id}`}>
                {name}
                {!!waiting && <span className="count">{waiting}</span>}
              </Link>
            </li>
          ))}
        <li>
          <Link to={`/w/${workspace.id}/new-team`}>
            <Plus size={16} /> Create a team
          </Link>
        </li>
      </ul>
    </details>
  );
}
