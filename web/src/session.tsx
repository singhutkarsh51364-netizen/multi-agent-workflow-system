import { createContext, type ReactNode, useContext } from "react";
import { Navigate, useLocation, useParams } from "react-router";
import { type Me, useData, type Workspace } from "./api";
import { Loading, Problem } from "./parts";

interface Session extends Me {
  reload: () => Promise<void>;
}

const SessionContext = createContext<Session | null>(null);

/** Loads who is signed in, and sends everybody else to the sign-in page. */
export function SignedIn({ children }: { children: ReactNode }) {
  const { data, error, reload } = useData<Me>("/me", 5);
  const location = useLocation();

  if (error?.status === 401) {
    return <Navigate to="/sign-in" replace state={{ from: location.pathname }} />;
  }
  if (!data) return error ? <Problem text={error.message} /> : <Loading />;
  return <SessionContext value={{ ...data, reload }}>{children}</SessionContext>;
}

export function useSession(): Session {
  const session = useContext(SessionContext);
  if (!session) throw new Error("useSession needs SignedIn around it");
  return session;
}

/** The workspace in the page's address. */
export function useWorkspace(): Workspace {
  const { workspaceId } = useParams();
  const workspace = useSession().workspaces.find(({ id }) => id === workspaceId);
  if (!workspace) throw new Error("useWorkspace needs the workspace layout around it");
  return workspace;
}

const LAST_WORKSPACE = "last-workspace";

export function rememberWorkspace(id: string) {
  localStorage.setItem(LAST_WORKSPACE, id);
}

/** Opens the workspace used last, or a team if there is one. */
export function OpenWorkspace() {
  const { workspaces } = useSession();
  const last = localStorage.getItem(LAST_WORKSPACE);
  const workspace =
    workspaces.find(({ id }) => id === last) ??
    workspaces.find(({ personal }) => !personal) ??
    workspaces[0];
  return <Navigate to={`/w/${workspace.id}`} replace />;
}
