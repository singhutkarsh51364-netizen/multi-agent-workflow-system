import { useCallback, useEffect, useRef, useState } from "react";

export type Status = "queued" | "running" | "waiting" | "done" | "stopped" | "failed";

export interface Workspace {
  id: string;
  name: string;
  personal: boolean;
  role: "owner" | "member";
  invite: string | null;
  waiting: number;
}

export interface Me {
  user: { id: string; name: string; email: string };
  demo: boolean;
  workspaces: Workspace[];
}

export interface Member {
  id: string;
  name: string;
  email: string;
  role: "owner" | "member";
  joined_at: string;
  seen_at: string;
  runs: number;
  active_runs: number;
}

export interface Step {
  agent: string;
  task: string;
  needs_earlier?: boolean;
}

export interface RunSummary {
  id: string;
  workspace_id: string;
  goal: string;
  status: Status;
  plan: Step[] | null;
  step: number;
  together: number;
  created_by: string;
  started_by: string;
  created_at: string;
  updated_at: string;
}

export interface TeamEvent {
  id: number;
  kind: string;
  agent: string;
  person: string;
  message: string;
  created_at: string;
}

export interface Comment {
  id: number;
  user_id: string;
  person: string;
  message: string;
  created_at: string;
}

export interface ListedRun extends RunSummary {
  comments: number;
}

export interface Run extends RunSummary {
  asks: "answer" | "plan";
  question: string;
  draft: string;
  answer: string;
  error: string;
  usage: string;
  can_retry: boolean;
  events: TeamEvent[];
  comments: Comment[];
}

export interface StoredDocument {
  name: string;
  pages: number;
  added_by: string;
  added_at: string;
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

export async function send<T = void>(method: string, path: string, body?: object): Promise<T> {
  const isFile = body instanceof FormData;
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body && !isFile ? { "Content-Type": "application/json" } : {},
      body: isFile ? body : body && JSON.stringify(body),
    });
  } catch {
    throw new ApiError("Can't reach the app. Check that it is still running.", 0);
  }
  const result = await response.json().catch(() => null);
  if (!response.ok) {
    throw new ApiError(result?.detail ?? "Something went wrong. Try again.", response.status);
  }
  return result;
}

/** Load something from the API and keep it fresh while the page is visible. */
export function useData<T>(path: string, everySeconds: number) {
  const [loaded, setLoaded] = useState<{ path: string; data: T }>();
  const [error, setError] = useState<ApiError>();
  const latest = useRef(0);

  const reload = useCallback(async () => {
    const request = ++latest.current;
    try {
      const data = await send<T>("GET", path);
      // A slow, older reply must not replace a newer one.
      if (request === latest.current) {
        setLoaded({ path, data });
        setError(undefined);
      }
    } catch (problem) {
      if (request === latest.current) setError(problem as ApiError);
    }
  }, [path]);

  useEffect(() => {
    reload();
    const refresh = () => {
      if (!document.hidden) reload();
    };
    const timer = setInterval(refresh, everySeconds * 1000);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      latest.current++;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [reload, everySeconds]);

  const data = loaded?.path === path ? loaded.data : undefined;
  return { data, error, reload };
}

/** Run a form or button action, with its progress and any problem to show next to it. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  const act = async (action: () => Promise<unknown>) => {
    setBusy(true);
    setProblem("");
    try {
      await action();
    } catch (error) {
      setProblem((error as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return { act, busy, problem };
}
