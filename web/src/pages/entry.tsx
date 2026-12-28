import { type FormEvent, type ReactNode, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { type Me, send, useAction, useData } from "../api";
import { AgentIcon, Loading, people, Problem } from "../parts";

const TEAM = [
  ["planner", "The planner splits your goal into steps."],
  ["researcher", "Specialists search, calculate and write."],
  ["supervisor", "The supervisor checks every step."],
];

function Entry({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="entry">
      <section className="pitch">
        <img src="/icon.svg" alt="" width="44" height="44" />
        <p className="big">Agents do the work. Your team makes the calls.</p>
        <ul>
          {TEAM.map(([agent, text]) => (
            <li key={agent}>
              <AgentIcon agent={agent} />
              {text}
            </li>
          ))}
        </ul>
        <p>When an agent isn't sure, it stops and asks one of you.</p>
      </section>
      <main>
        <h1>{title}</h1>
        {children}
      </main>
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
