import type { FormEvent } from "react";
import { useNavigate } from "react-router";
import { send, useAction } from "../api";
import { Problem } from "../parts";
import { useSession } from "../session";

export function NewTeamPage() {
  const session = useSession();
  const navigate = useNavigate();
  const { act, busy, problem } = useAction();

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const name = new FormData(event.currentTarget).get("name");
    act(async () => {
      const { id } = await send<{ id: string }>("POST", "/workspaces", { name });
      await session.reload();
      navigate(`/w/${id}/team`);
    });
  };
  return (
    <>
      <h1>Create a team</h1>
      <p className="lead">
        A team has its own runs, documents and memory. Your personal workspace stays private.
      </p>
      <form className="stack" onSubmit={submit}>
        <label>
          Team name
          <input name="name" maxLength={80} placeholder="Marketing" required />
        </label>
        <Problem text={problem} />
        <button type="submit" className="button main" disabled={busy}>
          Create team
        </button>
      </form>
    </>
  );
}
