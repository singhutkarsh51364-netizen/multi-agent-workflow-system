import {
  ChevronsUpDown,
  FileText,
  Hand,
  ListChecks,
  LogOut,
  type LucideIcon,
  Moon,
  Plus,
  Sun,
  Users,
  X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, Navigate, NavLink, Outlet, useLocation, useNavigate, useParams } from "react-router";
import { send, type Workspace } from "./api";
import { Avatar } from "./parts";
import { rememberWorkspace, useSession } from "./session";
import { useTheme } from "./theme";

export function Layout() {
  const { workspaceId } = useParams();
  const { workspaces, demo } = useSession();
  const { pathname } = useLocation();
  const workspace = workspaces.find(({ id }) => id === workspaceId);

  useEffect(() => {
    window.scrollTo(0, 0);
  }, [pathname]);
  useEffect(() => {
    if (workspace) rememberWorkspace(workspace.id);
  }, [workspace?.id]);

  if (!workspace) return <Navigate to="/" replace />;
  return (
    <>
      <a className="skip" href="#main">
        Skip to the page
      </a>
      <TopBar workspace={workspace} />
      {demo && (
        <p className="demo">
          Demo mode: the agents' replies are scripted. The README shows how to connect a real AI
          model.
        </p>
      )}
      <main id="main" tabIndex={-1}>
        {/* A new key starts the page's opening movement again. */}
        <div className="page" key={pathname}>
          <Outlet />
        </div>
      </main>
      <WaitingNotice />
    </>
  );
}

function TopBar({ workspace }: { workspace: Workspace }) {
  const { user } = useSession();
  const { theme, toggle } = useTheme();
  const navigate = useNavigate();
  const home = `/w/${workspace.id}`;
  const otherTheme = theme === "dark" ? "Use light colours" : "Use dark colours";

  const signOut = async () => {
    await send("POST", "/logout");
    navigate("/sign-in");
  };
  return (
    <header className="top">
      <Link className="logo" to={home} aria-label="Home">
        <img src="/icon.svg" alt="" width="36" height="36" />
      </Link>
      <Switcher workspace={workspace} />
      <nav aria-label="Workspace">
        <Item to={home} icon={ListChecks} label="Runs" />
        <Item to={`${home}/waiting`} icon={Hand} label="Needs you" count={workspace.waiting} />
        <Item to={`${home}/documents`} icon={FileText} label="Documents" />
        {!workspace.personal && <Item to={`${home}/team`} icon={Users} label="Team" />}
      </nav>
      <div className="me">
        <button type="button" onClick={toggle} aria-label={otherTheme} title={otherTheme}>
          {theme === "dark" ? <Sun size={19} /> : <Moon size={19} />}
        </button>
        <NavLink to={`${home}/account`} aria-label="Your account" title={user.name}>
          <Avatar name={user.name} />
        </NavLink>
        <button type="button" onClick={signOut} aria-label="Sign out" title="Sign out">
          <LogOut size={19} />
        </button>
      </div>
    </header>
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
      {!!count && (
        <span className="count" key={count}>
          {count}
        </span>
      )}
    </NavLink>
  );
}

function Switcher({ workspace }: { workspace: Workspace }) {
  const { workspaces } = useSession();
  const { pathname } = useLocation();
  const list = useRef<HTMLDetailsElement>(null);

  useEffect(() => {
    const close = (event?: Event) => {
      if (!list.current || list.current.contains((event?.target as Node) ?? null)) return;
      list.current.open = false;
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") close();
    };
    close();
    document.addEventListener("click", close);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("click", close);
      document.removeEventListener("keydown", onKey);
    };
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

const NOTICE_SECONDS = 12;

/** Says so, on any page, when agents in one of your workspaces start waiting for an answer. */
function WaitingNotice() {
  const { workspaces } = useSession();
  const { pathname } = useLocation();
  const [notice, setNotice] = useState<Workspace>();
  const before = useRef(new Map(workspaces.map(({ id, waiting }) => [id, waiting])));
  const total = workspaces.reduce((sum, { waiting }) => sum + waiting, 0);

  useEffect(() => {
    document.title = total ? `(${total}) Agentflow` : "Agentflow";
    return () => {
      document.title = "Agentflow";
    };
  }, [total]);
  useEffect(() => {
    const more = workspaces.find(({ id, waiting }) => waiting > (before.current.get(id) ?? 0));
    before.current = new Map(workspaces.map(({ id, waiting }) => [id, waiting]));
    if (more) setNotice(more);
  }, [workspaces]);
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(undefined), NOTICE_SECONDS * 1000);
    return () => clearTimeout(timer);
  }, [notice]);

  const current = workspaces.find(({ id }) => id === notice?.id);
  const alreadyThere = /\/(waiting|runs\/[^/]+)$/.test(pathname);
  return (
    <div role="status">
      {!!current?.waiting && !alreadyThere && (
        <div className="notice">
          <Hand size={20} />
          <span>
            The agents need an answer in <strong>{current.name}</strong>.
          </span>
          <Link to={`/w/${current.id}/waiting`} onClick={() => setNotice(undefined)}>
            Open
          </Link>
          <button type="button" aria-label="Close" onClick={() => setNotice(undefined)}>
            <X size={18} />
          </button>
        </div>
      )}
    </div>
  );
}
