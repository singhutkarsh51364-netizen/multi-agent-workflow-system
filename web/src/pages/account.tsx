import { type FormEvent, useState } from "react";
import { send, useAction } from "../api";
import { Avatar, Problem } from "../parts";
import { useSession } from "../session";

export function AccountPage() {
  const { user } = useSession();
  return (
    <>
      <h1>Your account</h1>
      <p className="details lead">
        <Avatar name={user.name} /> {user.email}
      </p>
      <NameForm />
      <PasswordForm />
    </>
  );
}

function NameForm() {
  const { user, reload } = useSession();
  const [name, setName] = useState(user.name);
  const { act, busy, problem } = useAction();
  const submit = (event: FormEvent) => {
    event.preventDefault();
    act(async () => {
      await send("PATCH", "/me", { name });
      await reload();
    });
  };
  return (
    <form className="stack" onSubmit={submit}>
      <h2>Name</h2>
      <label>
        The name your team sees
        <input
          value={name}
          autoComplete="name"
          maxLength={80}
          required
          onChange={(event) => setName(event.target.value)}
        />
      </label>
      <Problem text={problem} />
      <button type="submit" className="button" disabled={busy || name.trim() === user.name}>
        Save name
      </button>
    </form>
  );
}

function PasswordForm() {
  const { act, busy, problem } = useAction();
  const [saved, setSaved] = useState(false);
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = Object.fromEntries(new FormData(form));
    setSaved(false);
    act(async () => {
      await send("POST", "/me/password", fields);
      form.reset();
      setSaved(true);
    });
  };
  return (
    <form className="stack" onSubmit={submit}>
      <h2>Password</h2>
      <label>
        Current password
        <input name="current" type="password" autoComplete="current-password" required />
      </label>
      <label>
        New password
        <input
          name="new"
          type="password"
          autoComplete="new-password"
          minLength={8}
          maxLength={200}
          required
        />
        <small>At least 8 characters. Your other browsers will be signed out.</small>
      </label>
      <Problem text={problem} />
      {saved && <p role="status">Your new password is saved.</p>}
      <button type="submit" className="button" disabled={busy}>
        Change password
      </button>
    </form>
  );
}
