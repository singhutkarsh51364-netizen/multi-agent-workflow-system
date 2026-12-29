import { type FormEvent, type ReactNode, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { type Me, send, useAction, useData } from "../api";
import { AgentIcon, Loading, people, Problem } from "../parts";

// Where each agent floats around the form, as a share of the page, and its line to the form.
const AGENTS = [
  { agent: "planner", x: 13, y: 24, line: "M13 24 C 28 20, 34 40, 50 48" },
  { agent: "researcher", x: 20, y: 74, line: "M20 74 C 30 82, 38 60, 50 50" },
  { agent: "analyst", x: 78, y: 17, line: "M78 17 C 66 14, 64 36, 50 46" },
  { agent: "writer", x: 89, y: 50, line: "M89 50 C 76 56, 66 44, 50 48" },
  { agent: "supervisor", x: 77, y: 83, line: "M77 83 C 68 88, 62 64, 50 52" },
];

function Entry({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="entry">
      <div className="crew" aria-hidden="true">
        <svg viewBox="0 0 100 100" preserveAspectRatio="none">
          {AGENTS.map(({ agent, line }) => (
            <path key={agent} d={line} />
          ))}
        </svg>
        {AGENTS.map(({ agent, x, y }) => (
          <span key={agent} style={{ left: `${x}%`, top: `${y}%` }}>
            <AgentIcon agent={agent} size={30} />
            {agent}
          </span>
        ))}
      </div>
      <main>
        <p className="brand">
          <img src="/icon.svg" alt="" width="40" height="40" /> Agentflow
        </p>
        <h1>{title}</h1>
        {children}
      </main>
      <p className="promise">Agents do the work. Your team makes the calls.</p>
    </div>
  );
}

export function SignInPage() {
  const from = useLocation().state?.from ?? "/";
  const navigate = useNavigate();
  return (
    <Entry title="Sign in">
      <SignInForm onDone={() => navigate(from, { replace: true })} />
      <p>
        New here? <Link to="/sign-up">Create an account</Link>
      </p>
    </Entry>
  );
}

export function SignUpPage() {
  const navigate = useNavigate();
  return (
    <Entry title="Create your account">
      <SignUpForm onDone={() => navigate("/", { replace: true })} />
      <p>
        Have an account? <Link to="/sign-in">Sign in</Link>
      </p>
    </Entry>
  );
}

/** Where an invite link leads, whether or not the person has an account yet. */
export function JoinPage() {
  const { code = "" } = useParams();
  const navigate = useNavigate();
  const [hasAccount, setHasAccount] = useState(false);
  const invite = useData<{ team: string; members: number }>(`/invites/${code}`, 60);
  const me = useData<Me>("/me", 60);
  const { act, busy, problem } = useAction();

  const join = async () => {
    const { id } = await send<{ id: string }>("POST", `/invites/${code}`);
    navigate(`/w/${id}`, { replace: true });
  };

  if (invite.error) {
    return (
      <Entry title="This invite doesn't work">
        <Problem text={invite.error.message} />
        <Link to="/">Go to the app</Link>
      </Entry>
    );
  }
  if (!invite.data || (!me.data && !me.error)) return <Loading />;
  const title = `Join ${invite.data.team}`;
  const size = <p>{people(invite.data.members)} already in this team.</p>;

  if (me.data) {
    return (
      <Entry title={title}>
        {size}
        <button type="button" className="button main" disabled={busy} onClick={() => act(join)}>
          Join as {me.data.user.name}
        </button>
        <Problem text={problem} />
      </Entry>
    );
  }
  return (
    <Entry title={title}>
      {size}
      {hasAccount ? <SignInForm onDone={join} /> : <SignUpForm invite={code} onDone={join} />}
      <button type="button" className="link" onClick={() => setHasAccount(!hasAccount)}>
        {hasAccount ? "I need an account" : "I already have an account"}
      </button>
    </Entry>
  );
}

type Done = () => void | Promise<void>;

function SignInForm({ onDone }: { onDone: Done }) {
  const { act, busy, problem } = useAction();
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const fields = Object.fromEntries(new FormData(event.currentTarget));
    act(async () => {
      await send("POST", "/login", fields);
      await onDone();
    });
  };
  return (
    <form className="stack" onSubmit={submit}>
      <label>
        Email
        <input name="email" type="email" autoComplete="email" required />
      </label>
      <label>
        Password
        <input name="password" type="password" autoComplete="current-password" required />
      </label>
      <Problem text={problem} />
      <button type="submit" className="button main" disabled={busy}>
        Sign in
      </button>
    </form>
  );
}

function SignUpForm({ invite = "", onDone }: { invite?: string; onDone: Done }) {
  const { act, busy, problem } = useAction();
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const fields = Object.fromEntries(new FormData(event.currentTarget));
    act(async () => {
      await send("POST", "/signup", { ...fields, invite });
      await onDone();
    });
  };
  return (
    <form className="stack" onSubmit={submit}>
      <label>
        Your name
        <input name="name" autoComplete="name" maxLength={80} required />
      </label>
      <label>
        Email
        <input name="email" type="email" autoComplete="email" required />
      </label>
      <label>
        Password
        <input
          name="password"
          type="password"
          autoComplete="new-password"
          minLength={8}
          maxLength={200}
          required
        />
        <small>At least 8 characters</small>
      </label>
      <Problem text={problem} />
      <button type="submit" className="button main" disabled={busy}>
        Create account
      </button>
    </form>
  );
}
